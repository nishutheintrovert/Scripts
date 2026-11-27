@echo off

netsh advfirewall firewall add rule name="LocalSend TCP (Public)" dir=in action=allow protocol=TCP localport=53317 profile=public
netsh advfirewall firewall add rule name="LocalSend UDP (Public)" dir=in action=allow protocol=UDP localport=53317 profile=public
netsh advfirewall firewall add rule name="mDNS UDP (Public)" dir=in action=allow protocol=UDP localport=5353 profile=public

pause
