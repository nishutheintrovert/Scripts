from pathlib import Path
import re
import subprocess
import sys
import traceback


def _import_pyghidra():
    try:
        import pyghidra
    except ModuleNotFoundError as exc:
        if exc.name != "pyghidra":
            raise
        print(
            "\n\033[91m[Environment Error] 'pyghidra' is not installed in the active Python interpreter.\033[0m\n"
            f"  Active Python: {sys.executable}\n"
            "  Hint: Open the project workspace in VS Code or activate the PyGhidra venv before running.",
            file=sys.stderr,
        )
        sys.exit(1)
    return pyghidra


def _resolve_path(value, base_dir=None):
    path = Path(value).expanduser()
    if not path.is_absolute() and base_dir is not None:
        path = Path(base_dir) / path
    return path.resolve()


def _resolve_config(config):
    if not isinstance(config, dict):
        raise TypeError("config must be a dict")

    required = ("ghidra_dir", "project_dir", "project_name", "program_path", "output_dir")
    missing = [
        key
        for key in required
        if not config.get(key)
        or (isinstance(config.get(key), str) and not config[key].strip())
    ]
    if missing:
        raise ValueError(f"Missing required config keys: {', '.join(missing)}")

    base_dir = config.get("base_dir")
    ghidra_dir = _resolve_path(config["ghidra_dir"], base_dir)
    if not ghidra_dir.is_dir():
        raise FileNotFoundError(f"ghidra_dir not found: {ghidra_dir}")

    project_dir = _resolve_path(config["project_dir"], base_dir)
    if not project_dir.is_dir():
        raise FileNotFoundError(f"project_dir not found: {project_dir}")

    project_name = str(config["project_name"]).strip()
    gpr_path = project_dir / f"{project_name}.gpr"
    if not gpr_path.is_file():
        raise FileNotFoundError(f"Ghidra project file not found: {gpr_path}")

    output_dir = _resolve_path(config["output_dir"], base_dir)
    timeout = config.get("decompile_timeout", 120)
    if isinstance(timeout, bool) or not isinstance(timeout, int) or timeout <= 0:
        raise ValueError(f"decompile_timeout must be a positive int, got: {timeout!r}")

    return {
        "ghidra_dir": ghidra_dir,
        "project_dir": project_dir,
        "project_name": project_name,
        "program_path": str(config["program_path"]),
        "output_dir": output_dir,
        "decompile_timeout": timeout,
        "copy_to_clipboard": bool(config.get("copy_to_clipboard", True)),
    }


def get_next_output_file(output_dir):
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    numbers = []
    for path in output_dir.glob("*.txt"):
        match = re.fullmatch(r"(\d+)\.txt", path.name)
        if match:
            numbers.append(int(match.group(1)))

    next_number = max(numbers, default=0) + 1
    return output_dir / f"{next_number}.txt"


def copy_file_to_clipboard(path):
    escaped = str(Path(path).resolve()).replace("'", "''")
    powershell_command = (
        "Add-Type -AssemblyName System.Windows.Forms; "
        "$files = New-Object System.Collections.Specialized.StringCollection; "
        f"[void]$files.Add('{escaped}'); "
        "[System.Windows.Forms.Clipboard]::SetFileDropList($files)"
    )

    subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-STA",
            "-Command",
            powershell_command,
        ],
        check=True,
        capture_output=True,
        text=True,
    )


def clean_report(text):
    text = re.sub(r"\r\n|\r|\n", "\n", text)
    lines = [line.rstrip() for line in text.split("\n")]

    cleaned = []
    previous_blank = False

    for line in lines:
        is_blank = not line.strip()
        if is_blank:
            if not previous_blank:
                cleaned.append("")
        else:
            cleaned.append(line)
        previous_blank = is_blank

    return "\r\n".join(cleaned).strip() + "\r\n"


def _validate_symbol_target(target):
    if not isinstance(target, str):
        raise ValueError(f"Invalid symbol target: {target!r}")

    cleaned = target.strip()
    if not cleaned or cleaned == "*":
        raise ValueError(f"Invalid symbol target: {target!r}")

    if "*" in cleaned[:-1]:
        raise ValueError(
            f"Wildcard '*' is only supported at the end of a target: {target!r}"
        )

    return cleaned


def build_function_index(program):
    exact = {}
    entries = []
    iterator = program.getFunctionManager().getFunctions(True)

    while iterator.hasNext():
        fn = iterator.next()
        name_lower = fn.getName().lower()
        exact.setdefault(name_lower, []).append(fn)
        entries.append((name_lower, fn))

    return {"exact": exact, "entries": entries}


def find_functions(function_index, target):
    target_lower = _validate_symbol_target(target).lower()

    if target_lower.endswith("*"):
        prefix = target_lower[:-1]
        return [
            fn for name_lower, fn in function_index["entries"]
            if name_lower.startswith(prefix)
        ]

    if target_lower.endswith("$$"):
        return [
            fn for name_lower, fn in function_index["entries"]
            if name_lower.startswith(target_lower)
        ]

    return list(function_index["exact"].get(target_lower, ()))


def parse_rva(rva):
    if isinstance(rva, bool):
        raise ValueError(f"Invalid RVA: {rva!r}")

    if isinstance(rva, int):
        value = rva
    elif isinstance(rva, str):
        value = int(rva.strip(), 0)
    else:
        raise TypeError(f"Unsupported RVA type: {type(rva).__name__}")

    if value < 0:
        raise ValueError(f"RVA cannot be negative: {rva!r}")
    return value


def decompile_and_log(function, decompiler, monitor, log, timeout=120):
    log(f"FUNCTION: {function.getName()}")
    log(f"ADDRESS: {function.getEntryPoint()}")
    log(f"SIGNATURE: {function.getSignature()}")

    result = decompiler.decompileFunction(function, timeout, monitor)

    if result is not None and result.decompileCompleted():
        log("")
        log("----- DECOMPILED CODE -----")
        log(result.getDecompiledFunction().getC())
        log("----- END DECOMPILED CODE -----")
        return True

    log("[DECOMPILATION FAILED]")
    if result is not None:
        log(result.getErrorMessage())
    return False


def extract_functions(
    program,
    decompiler,
    monitor,
    targets,
    log,
    function_index=None,
    timeout=120,
):
    if not targets:
        return 0

    if function_index is None:
        function_index = build_function_index(program)

    failures = 0

    for target in targets:
        matches = find_functions(function_index, target)

        log("")
        log("=" * 70)
        log(f"TARGET: {target}")
        log(f"MATCH COUNT: {len(matches)}")
        log("=" * 70)

        if not matches:
            log("[NO MATCH FOUND]")
            continue

        for index, function in enumerate(matches, 1):
            log("")
            log(f"--- MATCH {index} ---")
            if not decompile_and_log(function, decompiler, monitor, log, timeout):
                failures += 1

    return failures


def extract_rva_functions(
    program,
    decompiler,
    monitor,
    rva_targets,
    log,
    timeout=120,
):
    if not rva_targets:
        return 0

    fm = program.getFunctionManager()
    image_base = program.getImageBase()
    failures = 0

    log("")
    log("=" * 70)
    log(f"DIRECT RVA FUNCTION EXTRACTION (IMAGE BASE: {image_base})")
    log("=" * 70)

    for label, rva in rva_targets:
        rva_int = parse_rva(rva)
        addr = image_base.add(rva_int)
        func = fm.getFunctionAt(addr) or fm.getFunctionContaining(addr)

        log("")
        log("-" * 70)
        log(f"RVA TARGET: {label} (RVA: 0x{rva_int:X} -> VA: {addr})")
        log("-" * 70)

        if func is None:
            log("[NO FUNCTION AT ADDRESS]")
            continue

        if func.getEntryPoint() != addr:
            log(
                f"[WARNING: RVA IS MID-FUNCTION, "
                f"ENCLOSING ENTRY POINT IS {func.getEntryPoint()}]"
            )

        if not decompile_and_log(func, decompiler, monitor, log, timeout):
            failures += 1

    return failures


def extract_callers(
    program,
    decompiler,
    monitor,
    caller_targets,
    log,
    function_index=None,
    timeout=120,
):
    if not caller_targets:
        return 0

    if function_index is None:
        function_index = build_function_index(program)

    reference_manager = program.getReferenceManager()
    function_manager = program.getFunctionManager()
    failures = 0

    log("")
    log("=" * 70)
    log("CALLER / CROSS-REFERENCE EXTRACTION")
    log("=" * 70)

    unique_callers = {}

    for target_name in caller_targets:
        matches = find_functions(function_index, target_name)

        log("")
        log("-" * 70)
        log(f"REFERENCE TARGET: {target_name}")
        log(f"TARGET MATCH COUNT: {len(matches)}")
        log("-" * 70)

        if not matches:
            log("[TARGET FUNCTION NOT FOUND]")
            continue

        for target_function in matches:
            target_address = target_function.getEntryPoint()

            log("")
            log(f"TARGET FUNCTION: {target_function.getName()}")
            log(f"TARGET ADDRESS: {target_address}")

            references = reference_manager.getReferencesTo(target_address)
            call_count = 0
            non_call_count = 0

            while references.hasNext():
                reference = references.next()
                if not reference.getReferenceType().isCall():
                    non_call_count += 1
                    continue

                call_count += 1
                from_address = reference.getFromAddress()
                caller = function_manager.getFunctionContaining(from_address)

                if caller is None:
                    log(f"[CALL REFERENCE WITHOUT CALLER FUNCTION] {from_address}")
                    continue

                caller_key = str(caller.getEntryPoint())
                if caller_key not in unique_callers:
                    unique_callers[caller_key] = {
                        "function": caller,
                        "references": [],
                    }

                unique_callers[caller_key]["references"].append({
                    "target": target_function.getName(),
                    "target_address": str(target_address),
                    "from_address": str(from_address),
                    "reference_type": str(reference.getReferenceType()),
                    "operand_index": reference.getOperandIndex(),
                })

            log(f"DIRECT CALL REFERENCES: {call_count}")
            log(f"NON-CALL REFERENCES IGNORED: {non_call_count}")

    log("")
    log("=" * 70)
    log(f"UNIQUE CALLER FUNCTIONS FOUND: {len(unique_callers)}")
    log("=" * 70)

    if not unique_callers:
        log("[NO DIRECT CALLERS FOUND]")
        return failures

    for index, caller_data in enumerate(unique_callers.values(), 1):
        caller = caller_data["function"]

        log("")
        log("#" * 70)
        log(f"CALLER {index} OF {len(unique_callers)}")
        log("#" * 70)
        log(f"CALLER: {caller.getName()}")
        log(f"CALLER ADDRESS: {caller.getEntryPoint()}")
        log(f"CALLER SIGNATURE: {caller.getSignature()}")
        log("")
        log("REFERENCES FROM THIS CALLER:")

        for ref in caller_data["references"]:
            log(f"  TARGET: {ref['target']} ({ref['target_address']})")
            log(f"  CALL SITE: {ref['from_address']}")
            log(f"  REFERENCE TYPE: {ref['reference_type']}")
            log(f"  OPERAND INDEX: {ref['operand_index']}")
            log("")

        log("CALLER DECOMPILATION:")
        if not decompile_and_log(caller, decompiler, monitor, log, timeout):
            failures += 1

        log("")
        log("=" * 70)

    return failures


def extract_rva_xrefs(
    program,
    decompiler,
    monitor,
    rva_targets,
    log,
    timeout=120,
):
    if not rva_targets:
        return 0

    reference_manager = program.getReferenceManager()
    function_manager = program.getFunctionManager()
    image_base = program.getImageBase()
    failures = 0

    log("")
    log("=" * 70)
    log(f"RVA / STRING LITERAL XREF EXTRACTION (IMAGE BASE: {image_base})")
    log("=" * 70)

    unique_funcs = {}

    for label, rva in rva_targets:
        rva_int = parse_rva(rva)
        target_address = image_base.add(rva_int)

        log("")
        log("-" * 70)
        log(f"RVA TARGET: {label} (RVA: 0x{rva_int:X} -> VA: {target_address})")
        log("-" * 70)

        references = reference_manager.getReferencesTo(target_address)
        ref_count = 0

        while references.hasNext():
            reference = references.next()
            ref_count += 1
            from_address = reference.getFromAddress()
            func = function_manager.getFunctionContaining(from_address)

            if func is None:
                log(
                    f"[REF WITHOUT CONTAINING FUNCTION] "
                    f"{from_address} ({reference.getReferenceType()})"
                )
                continue

            func_key = str(func.getEntryPoint())
            if func_key not in unique_funcs:
                unique_funcs[func_key] = {
                    "function": func,
                    "references": [],
                }

            unique_funcs[func_key]["references"].append({
                "label": label,
                "target_address": str(target_address),
                "from_address": str(from_address),
                "reference_type": str(reference.getReferenceType()),
            })

        log(f"TOTAL REFERENCES: {ref_count}")

    log("")
    log("=" * 70)
    log(f"UNIQUE REFERENCING FUNCTIONS FOUND: {len(unique_funcs)}")
    log("=" * 70)

    if not unique_funcs:
        log("[NO REFERENCING FUNCTIONS FOUND]")
        return failures

    for index, func_data in enumerate(unique_funcs.values(), 1):
        func = func_data["function"]
        log("")
        log("#" * 70)
        log(f"XREF FUNCTION {index} OF {len(unique_funcs)}")
        log("#" * 70)

        for ref in func_data["references"]:
            log(f"  TARGET: {ref['label']} ({ref['target_address']})")
            log(f"  FROM: {ref['from_address']} ({ref['reference_type']})")

        log("")
        if not decompile_and_log(func, decompiler, monitor, log, timeout):
            failures += 1

    return failures


def _ensure_target_list(name, value):
    if isinstance(value, (str, bytes)):
        raise TypeError(
            f"{name} must be a sequence of targets, not {type(value).__name__}"
        )
    try:
        return list(value)
    except TypeError as exc:
        raise TypeError(f"{name} must be an iterable of targets") from exc


def _validate_targets(targets, caller_targets, rva_xref_targets, rva_function_targets):
    targets = _ensure_target_list("targets", targets)
    caller_targets = _ensure_target_list("caller_targets", caller_targets)
    rva_xref_targets = _ensure_target_list("rva_xref_targets", rva_xref_targets)
    rva_function_targets = _ensure_target_list(
        "rva_function_targets", rva_function_targets
    )

    for name in (*targets, *caller_targets):
        _validate_symbol_target(name)

    for item in (*rva_xref_targets, *rva_function_targets):
        if (
            isinstance(item, (str, bytes))
            or not isinstance(item, (tuple, list))
            or len(item) != 2
        ):
            raise ValueError(f"RVA target must be a (label, rva) pair, got: {item!r}")
        _, rva = item
        parse_rva(rva)

    return targets, caller_targets, rva_xref_targets, rva_function_targets


def run_analysis(config, analyze):
    cfg = _resolve_config(config)
    pyghidra = _import_pyghidra()

    report = []

    def log(message=""):
        report.append(str(message))

    decompiler = None
    decompile_failures = 0
    failed = False

    try:
        pyghidra.start(install_dir=cfg["ghidra_dir"])

        from ghidra.app.decompiler import DecompInterface
        from ghidra.util.task import ConsoleTaskMonitor

        with pyghidra.open_project(
            cfg["project_dir"],
            cfg["project_name"],
            create=False,
        ) as project:
            with pyghidra.program_context(project, cfg["program_path"]) as program:
                monitor = ConsoleTaskMonitor()

                decompiler = DecompInterface()
                if not decompiler.openProgram(program):
                    raise RuntimeError(
                        f"Decompiler failed to open program: {decompiler.getLastMessage()}"
                    )

                result = analyze(program, decompiler, monitor, log)
                if isinstance(result, int) and not isinstance(result, bool):
                    decompile_failures = result

    except Exception:
        failed = True
        print("\n=== ERROR ===", file=sys.stderr)
        print(traceback.format_exc(), file=sys.stderr)

    finally:
        if decompiler is not None:
            try:
                decompiler.dispose()
            except Exception:
                pass

    if failed:
        sys.exit(1)

    output = clean_report("\n".join(report))
    output_path = get_next_output_file(cfg["output_dir"])

    with open(output_path, "w", encoding="utf-8", newline="") as output_file:
        output_file.write(output)

    line_count = len(output.splitlines())
    status = f"[{line_count} lines] {output_path.name}"
    if decompile_failures:
        status += f" ({decompile_failures} decompile failure(s))"

    print(f"\n\033[91m{status}\033[0m")

    if cfg["copy_to_clipboard"]:
        try:
            copy_file_to_clipboard(output_path)
        except Exception as exc:
            print(f"\n\033[91mCopy failed:\033[0m {exc}", file=sys.stderr)
            print(f"[Manually upload] \033[91m{output_path.name}\033[0m")


def run_targets(
    config,
    targets=(),
    caller_targets=(),
    rva_xref_targets=(),
    rva_function_targets=(),
):
    targets, caller_targets, rva_xref_targets, rva_function_targets = _validate_targets(
        targets,
        caller_targets,
        rva_xref_targets,
        rva_function_targets,
    )

    if not any((targets, caller_targets, rva_xref_targets, rva_function_targets)):
        print("No targets configured; skipping Ghidra startup.", file=sys.stderr)
        return

    cfg = _resolve_config(config)
    timeout = cfg["decompile_timeout"]

    def analyze(program, decompiler, monitor, log):
        function_index = (
            build_function_index(program)
            if (targets or caller_targets)
            else None
        )

        failures = 0
        failures += extract_functions(
            program,
            decompiler,
            monitor,
            targets,
            log,
            function_index=function_index,
            timeout=timeout,
        )
        failures += extract_rva_functions(
            program,
            decompiler,
            monitor,
            rva_function_targets,
            log,
            timeout=timeout,
        )
        failures += extract_callers(
            program,
            decompiler,
            monitor,
            caller_targets,
            log,
            function_index=function_index,
            timeout=timeout,
        )
        failures += extract_rva_xrefs(
            program,
            decompiler,
            monitor,
            rva_xref_targets,
            log,
            timeout=timeout,
        )
        return failures

    run_analysis(cfg, analyze)
