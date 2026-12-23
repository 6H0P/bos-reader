<img src="docs/icon.png" width="128" alt="">

# BOS Reader

A Mac app that reads your books and articles aloud in natural voices. Everything happens on your Mac:
your text is never sent anywhere, and nothing is filtered or censored.

- Reads EPUB books, text files, and anything you paste in
- 26 natural voices, American and British
- Highlights each sentence as it's read, and remembers your place
- Lets you fix how names are pronounced
- Has light and dark modes, and lets you choose the background color and reading font

BOS Reader is in beta, so expect some rough edges. If something goes wrong, please
[open an issue](https://github.com/6H0P/bos-reader/issues).

## Install

You need a Mac with Apple silicon (M1 or newer), macOS 15 or later, and about 6 GB of free space.
16 GB of memory is recommended.

1. Download **BOS-Reader.dmg** from the [latest release](https://github.com/6H0P/bos-reader/releases/latest).
2. Open it and drag **BOS Reader** into **Applications**.
3. Open BOS Reader. The first time, your Mac will say it can't check the app, because it isn't signed with a
   paid Apple developer account. Click **Done**.
4. Go to **System Settings > Privacy & Security**, scroll down, and click **Open Anyway** next to BOS Reader.
   You only do this once.
5. In the app, click **Download voices** (3.1 GB, once). You can add books while you wait, and listen as soon as
   it's done.

After the voice download, BOS Reader works offline.

## Using it

- Paste text, or click **Open a file** and choose an EPUB or text file. Books with copy protection won't open.
- Click any sentence to start reading from there. Space plays and pauses; the left and right arrows skip a sentence.
- For faster speeds, click **Prepare whole chapter** first so the voice can get ahead of you.
- Click the sun and moon switch at the top right to change between light and dark. Each keeps the color you chose for it.
- Click the gear, or press ⌘, (Command-comma), to change the background color or font.
- If a name sounds wrong, select it, click **Pronunciation**, and spell it the way it sounds.

Your library is kept in `~/Library/Application Support/BOS Reader`. To uninstall, delete the app and that folder.

## For developers

The app is a small local web server (Python) in a native window (Swift).

- `app/`: the server and page. `engine.py` runs the voices, `model_download.py` fetches the Qwen model,
  `text.py` and `epub.py` import and clean up text, `library.py` stores documents, `speech.py` creates and caches audio.
- `qwen/`: the Qwen worker process, its reference voices, and `model.json`, the pinned model files and their checksums.
- `mac/`: the window, the icon, and `build.sh`, which makes the app and disk image in a new folder under `dist/`.

To set it up you need [uv](https://docs.astral.sh/uv/) and the Xcode command line tools. Then:

```bash
uv sync && uv sync --project qwen
uv run python -m app.main   # http://localhost:8765, then click Download voices
uv run pytest
mac/build.sh
```

The server only accepts connections from the Mac it runs on.

## License

GPL 3.0. See [NOTICES.md](NOTICES.md) for the voices, models and packages it builds on.
