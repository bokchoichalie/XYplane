# XYplane

![XYplane](branding/svg/xyplane-logo-light.svg)

XYplane is a Windows desktop program for scientific graphs and data analysis, built with Qt (PySide6).

## Run from source

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m xyplane
```

## Build the Windows package

```powershell
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
powershell -NoProfile -ExecutionPolicy Bypass -File packaging\build.ps1 -Clean
```

The program is written to `dist\XYplane\XYplane.exe` and packed into `dist\XYplane-<version>-win64.zip`.

## License

Copyright (C) 2026 bokchoichalie

XYplane is free software: you can redistribute it and/or modify it under the terms of the GNU General Public
License as published by the Free Software Foundation, either version 3 of the License, or (at your option) any
later version. See [LICENSE](LICENSE).

XYplane bundles third-party software under their own licenses. See
[THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt). Regenerate it with
`.venv\Scripts\python.exe tools\third_party_notices.py` after changing dependencies.
