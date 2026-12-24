# Credits and licenses

BOS Reader's own code is under the GNU General Public License, version 3 (see `LICENSE`).

## Voices and models

- **Qwen3-TTS** by the Qwen team, Apache 2.0. The app downloads the
  [mlx-community conversion](https://huggingface.co/mlx-community/Qwen3-TTS-12Hz-1.7B-Base-8bit).
- Nineteen of the Qwen voices are based on short public domain recordings by volunteer readers at
  [LibriVox](https://librivox.org), taken from the [voice-zero](https://github.com/OwenTyme/voice-zero) collection (CC0).
  The names in the app are made up. The readers are not involved with BOS Reader and have not endorsed it.
  If one of these voices is based on yours and you would like it removed, open an issue.
- Robin and Quinn are based on recordings given to the
  [Unmute Voice Donation Project](https://unmute.sh/voice-donation) by Kyutai (CC0). These names are made up too, and the
  donors are not involved with BOS Reader and have not endorsed it.
- Imogen, Phoebe, Isla, Rupert and Miles are based on recordings from the
  [CSTR VCTK Corpus](https://doi.org/10.7488/ds/2645) (version 0.92) by Christophe Veaux, Junichi Yamagishi and Kirsten MacDonald,
  The Centre for Speech Technology Research, University of Edinburgh, copyright 2019, under the
  [Creative Commons Attribution 4.0 license](https://creativecommons.org/licenses/by/4.0/). For each voice, two sentences were
  joined, trimmed, set to an even volume and converted to 24 kHz. The names are made up, and neither the speakers nor the
  university are involved with BOS Reader or have endorsed it.
- George copies a short clip made with the synthetic voice UK_George in
  [Ming-3.0-tts](https://huggingface.co/inclusionAI/Ming-3.0-tts-0.5B) by inclusionAI, MIT license.
- Edmund, Hugh, Julian, Callum, Arthur and Sebastian are synthetic voices made with Qwen3-TTS VoiceDesign.

## Fonts

Josefin Sans, Lexend, Nunito and Quicksand come from [Google Fonts](https://github.com/google/fonts) and are unmodified.
They are under the SIL Open Font License 1.1. Each font's copyright and license are next to it in `app/static/fonts`.

## Python packages in the app

The app includes [Python](https://www.python.org) (PSF license) from
[python-build-standalone](https://github.com/astral-sh/python-build-standalone), and these packages. Each package's
own license text is inside the app, next to the package.

- annotated_doc 0.0.7: MIT
- annotated_types 0.8.0: MIT
- anyio 4.16.0: MIT
- attrs 26.1.0: MIT
- certifi 2026.11.20: Mozilla Public License 2.0 (MPL 2.0)
- cffi 2.1.1: MIT-0
- charset_normalizer 3.5.3: MIT
- click 8.5.1: BSD-3-Clause
- fastapi 0.168.4: MIT
- filelock 4.7.0: MIT
- fsspec 2026.9.0: BSD-3-Clause
- h11 0.16.0: MIT License
- httpcore2 2.18.1: BSD-3-Clause
- httpx2 2.18.1: BSD-3-Clause
- huggingface_hub 2.8.0: Apache Software License
- idna 3.22: BSD-3-Clause
- jinja2 3.1.6: BSD License
- jsonschema 4.26.0: MIT
- jsonschema_specifications 2025.9.1: MIT
- lxml 6.2.1: BSD-3-Clause
- markdown_it_py 4.4.0: MIT License
- markupsafe 3.0.4: BSD-3-Clause
- mdurl 0.1.2: MIT License
- miniaudio 1.73: MIT
- mlx 0.33.0: MIT
- mlx_audio 0.6.13: MIT
- mlx_metal 0.33.0: MIT
- numpy 2.5.5: BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0
- opentelemetry_api 1.46.2: Apache-2.0
- packaging 26.4: Apache-2.0 OR BSD-2-Clause
- pillow 13.0.0: MIT-CMU
- pycparser 3.12: BSD-3-Clause
- pydantic 2.14.4: MIT
- pydantic_core 2.50.5: MIT
- pydantic_extra_types 2.11.1: MIT
- pygments 2.21.1: BSD-2-Clause
- pypdfium2 5.16.0: BSD-3-Clause, Apache-2.0. Includes [PDFium](https://pdfium.googlesource.com/pdfium/) (BSD-3-Clause, Apache-2.0)
- python_multipart 0.0.37: Apache-2.0
- pyyaml 6.0.5: MIT License
- referencing 0.37.0: MIT
- regex 2026.12.19: Apache-2.0 AND CNRI-Python
- requests 2.34.2: Apache Software License
- rich 15.0.0: MIT License
- rpds_py 2026.9.1: MIT
- safetensors 0.8.0: Apache Software License
- sentencepiece 0.2.3: Apache-2.0
- shellingham 1.5.4: ISC License (ISCL)
- sounddevice 0.5.6: MIT
- soundfile 0.14.0: BSD License
- soxr 1.2.0: LGPL-2.1-or-later
- starlette 1.11.2: BSD-3-Clause
- tokenizers 0.23.3: Apache Software License
- tomlkit 0.15.3: MIT
- tqdm 4.70.2: MPL-2.0 AND MIT
- transformers 5.27.1: Apache 2.0 License
- truststore 0.10.5: MIT
- typer 0.29.5: MIT
- typing_extensions 4.16.0: PSF-2.0
- typing_inspection 0.4.5: MIT
- urllib3 2.8.1: MIT
- uvicorn 0.58.0: BSD-3-Clause
