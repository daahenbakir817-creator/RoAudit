# Install RoAudit

Download the [public preview](https://github.com/daahenbakir817-creator/RoAudit/releases/tag/v0.1.0-rc.1) and verify the downloaded files against [SHA256SUMS.txt](https://github.com/daahenbakir817-creator/RoAudit/releases/download/v0.1.0-rc.1/SHA256SUMS.txt).

## Studio plugin

1. Get [RoAudit.rbxmx](https://github.com/daahenbakir817-creator/RoAudit/releases/download/v0.1.0-rc.1/RoAudit.rbxmx).
2. Put it in your local plugins folder. In Studio, open the **Plugins** tab and choose **Plugins Folder**, or go there yourself:
   - Windows: `%LOCALAPPDATA%\Roblox\Plugins`
   - macOS: `~/Documents/Roblox/Plugins`
3. Restart Studio and open a place.
4. In the **Plugins** tab, choose **RoAudit** and then **Scan this place**.

The plugin reads scripts and opens them when you ask. It has no network code and changes nothing in your place. To remove it, delete the file.

**Also show findings in the script editor** adds RoAudit's findings for each script to Script Analysis. Checks that need several scripts, such as circular imports, appear only in the panel.

## Windows app

1. Get [RoAudit-windows-x64.zip](https://github.com/daahenbakir817-creator/RoAudit/releases/download/v0.1.0-rc.1/RoAudit-windows-x64.zip) and extract the whole file.
2. Double-click **Start RoAudit**. It opens in your browser.
3. Drop your place file on the page. In Studio, the File menu lets you save your game as a file.

There is nothing to install. The page is served by your own computer at an address only you can reach, and RoAudit stops when you close it. To remove RoAudit, delete the folder.

Windows may warn about files from the internet. RoAudit adds no program of its own to the ZIP: it runs through the official Python program, which is signed. Compare the SHA-256 value with the release page if you want to be sure. Never switch off Windows protection for it.

## Command line

You need [Python](https://www.python.org/downloads/) 3.11 or newer. Python 3.14 reads large binary place files much faster.

```sh
python -m pip install .
roaudit scan path/to/game.rbxl
roaudit app
```

Or use the single file `roaudit.pyz`, which needs no installation:

```sh
python roaudit.pyz scan path/to/game.rbxl
```

On macOS and Linux the command is often `python3`.

## Build the files yourself

```sh
python -m pip install -e .
python scripts/plugin.py              # dist/RoAudit.rbxmx
python scripts/zipapp.py roaudit.pyz
python scripts/windows.py --runtime python-3.14.11-embed-amd64.zip
```

The last command needs the embeddable package for Windows x64 from [python.org](https://www.python.org/downloads/windows/). Its hash is checked.


Build the Python wheel with `python -m build --wheel` in an environment with the build frontend installed. For an offline install use `python -m pip install --no-index --no-deps ./roaudit-0.1.0rc1-py3-none-any.whl` from the directory containing the wheel.
