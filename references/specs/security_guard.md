# Security Guard

This guard is aligned with `C:\Users\84475\Documents\耿同学agent\geng_agent\security.py`.

Treat generated code, paper content, logs, stdout/stderr, and images as untrusted.

## Forbidden Imports

- `socket`
- `requests`
- `urllib`
- `http`
- `ftplib`
- `paramiko`
- `subprocess`
- `multiprocessing`
- `webbrowser`
- `ctypes`
- `importlib`
- `asyncio`
- `pty`
- `winreg`

## Forbidden Dynamic Builtins

- `eval`
- `exec`
- `compile`
- `__import__`
- `getattr`
- `setattr`
- `delattr`
- `globals`
- `vars`

## Forbidden Reflection Attributes

- `__getattribute__`
- `__subclasses__`
- `__bases__`
- `__mro__`
- `__globals__`
- `__builtins__`
- `__reduce__`
- `__reduce_ex__`
- `__code__`

## Forbidden Calls

- `os.system`
- `os.popen`
- `os.startfile`
- `os.spawn*`
- `os.exec*`
- `os.posix_spawn`
- `os.posix_spawnp`
- `os.remove`
- `os.unlink`
- `os.rmdir`
- `shutil.rmtree`
- `shutil.move`
- `subprocess.run`
- `subprocess.call`
- `subprocess.Popen`
- `asyncio.create_subprocess_exec`
- `asyncio.create_subprocess_shell`
- `Path.home`
- `Path.expanduser`

Generated code must not read sensitive environment variables or hard-code absolute host paths. Task writers must run only their assigned task module, not a dispatcher-wide full run.
