# Sin Tax

A price helper for Path of Exile 2. Hover an item in game, press Ctrl+C, and it tells you whether to sell it and for how much.

**[Download the newest version](https://github.com/excluesiive-cell/Sin-Tax/releases/latest/download/Sin-Tax.exe)** (Windows)

Windows may say it doesn't know the app, because it has no paid Windows certificate: press **More info**, then **Run anyway**. Check the download first if you like, see below.

Prices are estimates from live listings, not a promise. Not affiliated with or endorsed by Grinding Gear Games.

## Check your download

Every release lists its SHA-256 in `SHA256SUMS.txt`. Compare it with your file in PowerShell:

```powershell
Get-FileHash .\Sin-Tax.exe -Algorithm SHA256
```

GitHub also keeps a proof that the file was built from this source. With the [GitHub CLI](https://cli.github.com):

```powershell
gh attestation verify .\Sin-Tax.exe -R excluesiive-cell/Sin-Tax
```

## Security & Privacy

**What it accesses**

- **Your PC:** it runs as a normal user and reads copied text, to spot items, and new lines in the game's log, to notice sales.
- **The game:** it never reads the game's memory or changes its files. If you pick a check button (off by default), it presses Ctrl+C once each time you press that button.
- **No ads and no usage tracking.** Your items and sales are saved on your PC.

**What leaves your PC**

- **Without an account:** requests for updates and prices. Like any website, those services see your IP address.
- **With an account:** your email, name, profile, level and medals, online status, and what you post. Your sales are shared with friends only if you switch that on. You can delete your account in the app.
- **With the Chrome add-on:** it reads your sales history and listings from the Path of Exile trade site and passes them to Sin Tax on your PC only.

**How updates work**

- It checks GitHub 15 seconds after starting, then every 5 minutes. **Nothing installs until you press Update.**
- An update is refused unless it comes from this repository, carries a valid signature, and matches the signed size and SHA-256. The signing key is not on GitHub. The code: [`shell/updater.go`](shell/updater.go).

## What it does on your PC

It runs as a normal user and never asks for administrator rights.

| | |
|---|---|
| **Clipboard** | Reads copied text while it's open, to spot items. |
| **Keyboard** | Only if you pick a check button (off by default): it watches that one button, and presses Ctrl+C once per press while the game is in front. Nothing else is ever sent to the game. |
| **Game files** | Reads new lines in the game's `Client.txt` log, to notice a sale. It doesn't read the game's memory or change its files. |
| **Its own files** | `%LOCALAPPDATA%\Sin Tax` (your data) and `%LOCALAPPDATA%\Programs\Sin Tax`, or the folder you pick. |
| **Windows** | Start Menu and Desktop shortcuts, and an entry in Settings > Apps so you can uninstall it. It doesn't start with Windows. |
| **An older Sin Tax** | On first start it copies saved items from `Documents\PoE2 Price Checker`, if that exists. |

It connects to:

| Address | Why |
|---|---|
| `poe.ninja` | Currency and item prices |
| `poe2fun.com` | How often items sell |
| `api.github.com`, `github.com` | Updates |
| `vblgklbuorkszekvcvim.supabase.co` | The Hideout and friends, only if you make an account. Your sales are shared with friends only if you switch that on (off by default). |
| `www.pathofexile.com` | Only through the optional Chrome add-on: it uses your signed-in browser to read your sales history and search listings. It never reads cookies, buys or messages anyone. |
| `127.0.0.1` | The app's own window, engine and add-on talking to each other on your PC |

## Build it yourself

You need Windows, Go 1.27.4, Python 3.15.2 from [python.org's zip](https://www.python.org/ftp/python/3.15.2/python-3.15.2-amd64.zip) and [esbuild](https://esbuild.github.io) 0.28.2 saved as `tools\esbuild.exe`.

```powershell
python build.py --out Sin-Tax.exe
```

The same versions give the same file: this source builds release 2.2 byte for byte.

| Folder | |
|---|---|
| `shell/` | The Windows app: window, installer, updater (Go) |
| `engine/` | Everything that decides a price (Python) |
| `ui/` | The page you see |
| `addon/` | The optional Chrome add-on |
| `cloud/` | The database rules behind accounts. The key in there is the public one every copy of the app has. |
| `tools/` | Build helpers and the release signer |

## Releasing

1. Raise `appVersion` in `shell/main.go`, commit, and push a tag such as `v2.3`. GitHub builds a draft release.
2. Download the draft's exe and sign it on your own PC with `tools/release` (how: top of its `main.go`).
3. Add `latest.json` to the draft and publish it. Never replace the exe.

## Something wrong?

Open an [issue](https://github.com/excluesiive-cell/Sin-Tax/issues). For a security problem, use [a private report](https://github.com/excluesiive-cell/Sin-Tax/security/advisories/new).

## Licence and credits

[MIT](LICENSE). The Chrome add-on is based on [poe-history-addon](https://github.com/Ktsierra/poe-history-addon) by Ktsierra (MIT, [licence](addon/LICENSE)). Passive tree data comes from Grinding Gear Games' [official export](https://github.com/grindinggear/poe2-skilltree-export). Game names and data belong to Grinding Gear Games.
