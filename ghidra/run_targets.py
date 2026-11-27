from pathlib import Path

from ghidra_engine import run_targets


CONFIG = {
    "base_dir": Path(__file__).resolve().parent,
    "ghidra_dir": r"C:\path\to\ghidra_12.x_PUBLIC",
    "project_dir": r"C:\path\to\ghidra_project",
    "project_name": "ProjectName",
    "program_path": "/libil2cpp.so",
    "output_dir": "temp",
    "decompile_timeout": 120,
    "copy_to_clipboard": True,
}

# Exact name ("Class$$Method"), wildcard prefix ("Class$$Method*"), or whole class ("Class$$")
TARGETS = [
    # "ClassName$$MethodName",
    # "ClassName$$MethodPrefix*",
    # "ClassName$$",
]

# Direct call callers of these functions
CALLER_TARGETS = [
    # "ClassName$$CalleeMethod",
]

# Data/code XREFs to raw RVAs from stringliteral.json or dump.cs: (label, rva)
RVA_XREF_TARGETS = [
    # ("SomeStringLiteral", "0x123456"),
]

# Optional direct function decompilation by dump.cs RVA: (label, rva)
RVA_FUNCTION_TARGETS = [
    # ("SomeFunction", 0x123456),
]


if __name__ == "__main__":
    run_targets(
        CONFIG,
        targets=TARGETS,
        caller_targets=CALLER_TARGETS,
        rva_xref_targets=RVA_XREF_TARGETS,
        rva_function_targets=RVA_FUNCTION_TARGETS,
    )
