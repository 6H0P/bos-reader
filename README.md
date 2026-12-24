<img src="docs/icon.png" width="128" alt="">

# BOS Reader

A Mac app that reads your books and articles aloud in natural voices. Everything happens on your Mac:
your text is never sent anywhere, and nothing is filtered or censored.

- Reads EPUB books, PDFs, text files, and anything you paste in
- 33 natural voices, American and British
- Shows headings, quotations, italics and lines of poetry from EPUB books as they were meant to look, even in books that
  don't label them
- Highlights each sentence as it's read, and remembers your place
- Keeps your library in collections that you name, with sorting and title search
- Lets you fix how names are pronounced
- Reads or exports just the part you highlight, and looks up words in your Mac's own dictionary
- Exports a chapter as an M4A file, to listen to on a phone or anywhere else
- Has light and dark modes, and lets you choose the background color, reading font and text size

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

- Paste text, or click **Import** and choose an EPUB, PDF or text file. Books with copy protection won't open.
- After an update that shows books better, import an EPUB again to improve the copy you have. You keep your place.
- PDFs become plain flowing text, without the page numbers and repeated headings. Scanned PDFs, which are pictures of pages,
  need to go through text recognition (OCR) first.
- To rename something, point at it in the library and click the pencil. Your original file isn't changed.
- To put something in a collection, click its tag button in the library, or the tag at the top while reading. The menu
  next to **Your library** then shows one collection at a time. Each item can be in one collection.
- At the end of a chapter, click **Continue**, or scroll to the bottom and then scroll again.
- Click any sentence to start reading from there. Space plays and pauses; the left and right arrows skip a sentence.
- Click **Options** at the bottom right to change the voice or speed, or to export the chapter as an M4A file.
- Highlight some text and right-click it to hear only that part, save it as an M4A file, or copy it. Right-click any word to look
  it up, or to read or save just its sentence. When it's done, BOS Reader still has your place.
- For faster speeds, click **Prepare whole chapter** first so the voice can get ahead of you.
- Click the sun and moon switch at the top right to change between light and dark. Each dark color has a light partner.
- Click the gear, or press ⌘, (Command-comma), to change the background color, font or text size.
- If a name sounds wrong, select it, click **Options**, then **Pronunciation**, and spell it the way it sounds.

Your library is kept in `~/Library/Application Support/BOS Reader`. To uninstall, delete the app and that folder.

## For developers

The app is a small local web server (Python) in a native window (Swift).

- `app/`: the server and page. `engine.py` runs the voices, `model_download.py` fetches the Qwen model,
  `text.py`, `epub.py` and `pdf.py` import and clean up text, `library.py` stores documents, `speech.py` creates and caches audio.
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
