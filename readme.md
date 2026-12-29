# 📝 YouTube to Medium Automation

## ⚡️ The Game-Changer Script You Will Always Be Grateful For!

**Automate the process of converting YouTube video content into Medium articles 🎥📝**

This program not only converts video transcripts extremely well into beautiful, SEO-optimized articles with images and captions, but also removes any "transcript-like" writing. It produces a real, professional article from a video instead.

- [⚙️ Requirements](#%EF%B8%8F-requirements)
- [📦 Installation](#-installation)
- [🪄 Usage](#-usage)
- [📖 Compile articles into a book](#-compile-articles-into-a-book)
- [🛠️ Configuration](#%EF%B8%8F-configuration)
- [👨‍🍳 Who is the creator?](#‍-who-created-this-transformation-script)
- [🎬 Demo](#-demo)
- [⚠️ Disclaimer](#%EF%B8%8F-disclaimer)
- [⚖️ License](#%EF%B8%8F-license)

![Automation: Convert videos into articles](promo-assets/demo-turn-videos-to-medium-posts.gif)


## ⚙️ Requirements
 * [Python v3.10](https://www.python.org/downloads/) or higher 🐍
 * A Google account with YouTube API access 🎬
 * An OpenAI API key 🧠
 * For Medium publishing, an existing integration token. [Medium no longer supports its API](https://github.com/Medium/medium-api-docs), so availability is not guaranteed. You can generate and save articles without publishing by setting `PUBLISH_PLATFORMS` to `[]`.


## 📦 Installation

1. Clone this repository:
   ```console
   git clone https://github.com/pH-7/youtube-to-medium-blog-posts-automation.git &&
   cd youtube-to-medium-blog-posts-automation
   ```

2. Create and activate a virtual environment (recommended on macOS and other systems to avoid conflicts with system-managed Python installations; [PEP 668](https://peps.python.org/pep-0668/) prevents modifying these environments directly):
   ```console
   python3 -m venv .venv && source .venv/bin/activate
   ```

3. Install the required Python packages:
   ```console
   pip install -r requirements.txt
   ```

4. Set up your configuration file:
   - Copy the valid JSON example: `cp example.config.json config.json`.
   - Edit `config.json` with your API keys and YouTube [Channel ID](https://www.youtube.com/account_advanced). The annotated example below uses comments for explanation; JSON files cannot contain comments.
     ```jsonc
     {
       "PUBLISH_PLATFORMS": ["medium"], // Platforms to publish to

       "MEDIUM_ACCESS_TOKEN": "YOUR_MEDIUM_ACCESS_TOKEN",
       "MEDIUM_EN_PUBLICATION_ID": null,
       "MEDIUM_FR_PUBLICATION_ID": null,
       "MEDIUM_TECH_PUBLICATION_ID": null,
       "POST_TO_PUBLICATION": false, // Whenever we want the post to be published to a specified Medium's publication ID or not

       "OPENAI_API_KEY": "YOUR_OPENAI_API_KEY",
       "OPENAI_MODEL": "gpt-4.1", // non-reasoning models like "gpt-4.1", "gpt-4.1-mini"
       "USE_EDITORIAL_BRIEF": true,
       "ARTICLE_REVISION_MODE": "always", // "always", "auto", or "off"
       "UNSPLASH_ACCESS_KEY": "YOUR_UNSPLASH_KEY",
       "PUBLISH_STATUS": "draft", // "draft" or "publish"

       // Niche configurations
       "NICHES": {
         "self-help": {
           "YOUTUBE_CHANNEL_ID": "YOUR_SELF_HELP_CHANNEL_ID",
           "SOURCE_LANGUAGE": "fr",
           "OUTPUT_LANGUAGES": ["en", "fr"],
           "UNSPLASH_PREFERRED_PHOTOGRAPHER": "pierrehenry", // Optional. Mention a preferred Unsplash photographer (e.g. pierrehenry)
           "ARTICLES_BASE_DIR": "articles"
         },
         "tech": {
           "YOUTUBE_CHANNEL_ID": "YOUR_TECH_CHANNEL_ID",
           "SOURCE_LANGUAGE": "en",
           "OUTPUT_LANGUAGES": ["en"],
           "UNSPLASH_PREFERRED_PHOTOGRAPHER": null,
           "ARTICLES_BASE_DIR": "articles/tech"
         }
       },

       // Active niche to process ("self-help" or "tech" or "all")
       "ACTIVE_NICHE": "all",

       // Optional: compile saved articles into books (see "Compile articles into a book")
       "BOOK": {
         "AUTHOR": "Your Name",
         "OUTPUT_DIR": "books",
         "FORMATS": ["epub", "pdf"], // "epub", "pdf", or both
         "PAGE_SIZE": "6in 9in", // KDP trim size for the PDF interior
         "EMBED_IMAGES": true,
         "MIN_PAGES": 90, // aim for a book of at least this many pages
         "MAX_PAGES": 110, // ...and at most this many
         "WORDS_PER_PAGE": 250, // used to estimate the page count
         "RIGHTS": "Copyright © 2026 Your Name. All rights reserved.",
         "COLLECTIONS": [
           {
             "title": "The Productivity System",
             "subtitle": "Focused work, less overwhelm",
             "source_dir": "articles",
             "language": "en",
             "topics": ["productivity", "time management", "focus"]
           }
         ]
       }
     }
     ```

     **Publishing:**
     - Set `PUBLISH_PLATFORMS` to `["medium"]`.
     - **Medium** receives semantic HTML with one title, a kicker and subtitle in the positions Medium recognizes, and images rendered as figures with captions.
     - Medium is only used when its credentials are present; otherwise it is skipped with a clear message.
     - `PUBLISH_STATUS` (`"draft"` or `"publish"`) is honoured.
     - Set `PUBLISH_PLATFORMS` to `[]` to disable external publishing, even when credentials are present.
     - Up to five topics are saved locally. Medium's documented API uses only the first three tags and ignores tags longer than 25 characters.
     - Articles are saved before publishing. Failed posts are retained with a `not_published_` filename and retried on a later run without regenerating the article.
     - The published URL is recorded in the saved article's Markdown metadata.
     - If a publishing request times out, or a successful post cannot be recorded locally, check Medium before retrying. The API provides no idempotency key, so the remote outcome may be uncertain.

     **Article quality:**
     - `USE_EDITORIAL_BRIEF` makes the model inspect evenly sampled transcript excerpts before drafting and validates every cited evidence snippet.
     - `ARTICLE_REVISION_MODE` controls one source-constrained editing pass: `"always"`, `"auto"`, or `"off"`.
     - Article generation uses up to 61,200 transcript characters for short videos, 153,000 for medium videos, 306,000 for long videos, and 459,000 for videos over one hour. This keeps more examples and supporting detail available to the writer.
     - Videos from 10 to 25 minutes target 1,200 to 1,900 words. Longer videos receive progressively larger targets, while every tier may finish earlier when the source does not support more detail.
     - Kicker, title and subtitle are generated as separate fields, then composed once so the Medium API title and visible title stay in sync.

     **Multi-Niche Support:**
     - The script now supports multiple content niches (self-help and tech)
     - Each niche has its own YouTube channel, languages, and custom prompts
     - Set `ACTIVE_NICHE` to `"all"`, `"self-help"`, or `"tech"` to control which niches to process
     - Tech niche is optimized for "NextGen Dev: AI & Code" technical content

     Alternatively, you can refer to `example.config.json` in the project.

5. Set up YouTube API credentials:
   - Go to the [Google Developers Console](https://console.developers.google.com/)
   - Create a new project and enable the **YouTube Data API v3**
   - Create credentials (OAuth 2.0 Client ID) for a desktop application. Select **External** for **Use Type**
   - Download the client configuration and save it as `client_secrets.json` in the project root directory

6. Lastly, get your Unsplash Access Key at https://unsplash.com/oauth/applications/new


## 🪄 Usage

To run the script, use the following command in the project root directory:

```console
python transform-youtube-videos-to-medium-posts.py
```

**Selecting which niche to process:**
- Edit `ACTIVE_NICHE` in `config.json`:
  - `"all"` - processes all configured niches
  - `"self-help"` - processes only self-help niche
  - `"tech"` - processes only tech niche

The default `_publisher_closing_guidance` function contains my own promotional links. Replace that guidance with your own resources before generating articles for another author.

**The script will:**
1. Fetch recent videos from your YouTube channel(s)
2. Transcribe each video
3. Build a source-backed editorial brief and generate a focused article from evenly distributed transcript excerpts
4. Run one source-constrained editing pass when configured
5. Generate the kicker, title and subtitle as separate Medium masthead fields
6. Create relevant tags for the article
7. Fetch relevant images from Unsplash (two to four image slots, depending on article length)
8. Embed the images at safe Markdown block boundaries
9. Save the article locally, then send it to the configured publisher with semantic HTML
10. Update the saved Markdown file with its Medium URL after a successful post
11. Report publishing issues in the terminal
12. Wait between processed videos to respect the existing rate limit

**Note:** The script posts articles as drafts by default. To change this, modify the `PUBLISH_STATUS` to "publish" in the `config.json` file.

## 📖 Compile articles into a book

Once you have a folder of generated articles, you can bundle them into a polished, ready-to-publish **EPUB/PDF book** — perfect for [Amazon KDP](https://kdp.amazon.com/), Apple Books, Kobo, or simply sharing a PDF.

```console
python transform-youtube-videos-to-medium-posts.py --make-book
```

Each book is curated around **one coherent topic** and trimmed to a **target page count** (e.g. 90-110 pages), so every volume reads like a real, focused book rather than a dump of every article.

Not sure which topics you have enough material for? List them first:

```console
python transform-youtube-videos-to-medium-posts.py --list-topics
```

Then compile the books defined in your `config.json`:

```console
python transform-youtube-videos-to-medium-posts.py --make-book
```

This reads the optional `BOOK` section of `config.json` and produces one book per entry in `COLLECTIONS`:

| Option | Description |
| --- | --- |
| `AUTHOR` | Author name written into the book metadata and title page. |
| `OUTPUT_DIR` | Where the generated `.epub`/`.pdf` files are written (default `books`). |
| `FORMATS` | Any of `"epub"`, `"pdf"` (default both). |
| `PAGE_SIZE` | PDF trim size, e.g. `"6in 9in"` (a common KDP paperback size). |
| `EMBED_IMAGES` | Download and embed article images so the book is self-contained. |
| `MIN_PAGES` / `MAX_PAGES` | Target page range; chapters are added until the range is reached. |
| `WORDS_PER_PAGE` | Words-per-page used to estimate length (default `250`, calibrated for 6x9in). |
| `RIGHTS` | Copyright-page text (a sensible default is generated when omitted). |
| `COLLECTIONS` | One book per entry (see below). |

**Each collection** supports: `title`, `subtitle`, `source_dir`, `topics` (tags that define the book's subject), `exclude_topics`, `match` (`"any"` or `"all"`), `min_pages`, `max_pages`, `max_chapters`, `words_per_page`, `language`, `recursive`, `cover_image`, `page_size`, `embed_images`, and `rights`.

If `COLLECTIONS` is omitted, one book is compiled per configured niche using its `ARTICLES_BASE_DIR`.

**How chapters are built:**
- Each Markdown article becomes one chapter, titled from its `optimized_title` metadata.
- Duplicate articles (e.g. accented vs. un-accented file names) are removed automatically.
- Only chapters whose tags match the collection's `topics` are included, so the book stays on one accurate subject.
- Chapters are ordered chronologically (oldest first) and added until the `MIN_PAGES`/`MAX_PAGES` range is met; the estimated page count is printed as it compiles.
- Unpublished drafts (`not_published_*`) are skipped.
- Blog-only bits (embedded YouTube videos, the leading kicker line, the trailing "listen to my podcast / join my mailing list" promo) are stripped; images and their captions are kept as proper figures.
- Both formats get a **title page** and a **copyright page**; the PDF also gets a table of contents with page numbers and page numbering, ready for Amazon KDP.

**About PDF generation:** the EPUB exporter is pure Python and always works. The PDF exporter uses [weasyprint](https://weasyprint.org/), which needs native libraries. On macOS:

```console
brew install pango
pip install weasyprint
```

If weasyprint is unavailable, the PDF step is skipped with a clear message and the EPUB is still produced.

🙃 Enjoying this project? **[Offer me a coffee](https://ko-fi.com/phenry)** (**spoiler alert**: I love almond flat white 😋)

![Script running, converting YouTube videos to Medium articles](promo-assets/example-script-converter-running.png "Example how the videos to blog posts convertor works")


## 🛠️ Configuration

You can modify the following in the script:
- The YouTube page size (change `maxResults` in `get_videos_page`, declared inside `get_channel_videos`). Pagination still processes every eligible video.
- The transcript context and article length ranges (change `_article_generation_limits`)
- The number of tags to generate (modify the prompt in `generate_tags` function)



## Checks before a public commit

Run the tests without real credentials or private articles:

```console
python -m unittest discover -s tests
```

Install [Gitleaks](https://github.com/gitleaks/gitleaks) and enable the repository's commit hooks once per clone:

```console
brew install gitleaks  # macOS; use the upstream installation instructions elsewhere
git config core.hooksPath .githooks
```

The pre-commit check reads the exact Git index, including unchanged files. Demo media are pinned to reviewed Git blob fingerprints in `.public-files`; changed recordings or images need a new visual review before their fingerprints are approved. It rejects files outside `.public-files`, credential-file names, symlinks, and secret findings. The pre-push check scans the complete history reachable from each pushed commit. Missing tools, scan errors, and timeouts block publication. Scanner exceptions and inline allow comments cannot suppress findings.

GitHub also runs the approved-file and history checks with read-only permissions. Native GitHub secret scanning and push protection provide an additional check.

Review `git diff --cached` before every commit. Add a new path to `.public-files` only after confirming it is useful project content and contains no private data. Keep `config.json`, OAuth credentials, generated articles, and private course or book-production files local. Ignore rules do not remove files already committed in history. Automated checks support this review; they cannot identify every kind of confidential information.

---

## 👨‍🍳 Who created this transformation script?

[![Pierre-Henry Soria](https://s.gravatar.com/avatar/a210fe61253c43c869d71eaed0e90149?s=200)](https://ph7.me 'Pierre-Henry Soria personal website')

**[Pierre-Henry Soria](https://github.com/pH-7)**. A **super passionate engineer** who loves automating efficiently content creation! 🚀 Enthusiast for YouTube, AI, learning, and writing of course! 😊 Find me at [pH7.me](https://ph7.me) 💫

☕️ Enjoying this project? **[Offer me a coffee](https://ko-fi.com/phenry)** (spoiler alert: I love almond flat white 😋)

[![@phenrysay][x-icon]](https://x.com/phenrysay) [![YouTube Tech Videos][youtube-icon]](https://youtu.be/5JA2rq6TFwM "My YouTube Tech Channel") [![pH-7][github-icon]](https://github.com/pH-7) [![BlueSky][bsky-icon]](https://bsky.app/profile/pierrehenry.dev "Follow Me on BlueSky")


## 🎬 Demo

See the script in action with these demonstration videos:

>  Articles conversion in French language

https://github.com/user-attachments/assets/0799a526-9d98-44e1-b875-7b5d510804c6

> Article conversion from English videos

https://github.com/user-attachments/assets/f951fd14-aec6-4c75-860c-c4297aba254d


## 🎥 I show you EVERYTHING 🤫

[![I've built a script that automatically publishes my videos to well-written English articles](https://i1.ytimg.com/vi/5JA2rq6TFwM/sddefault.jpg)](https://youtu.be/5JA2rq6TFwM)

[▶ Here to Watch on YouTube](https://youtu.be/5JA2rq6TFwM)


## ⚠️ Disclaimer

Please keep in mind that this **Videos to (Medium) Posts Converter** project is for educational purposes only. Ensure you always comply with YouTube's terms of service and Medium's API usage guidelines and policy when using this script.


## ⚖️ License

**YouTube to Medium Automation** script is generously distributed under the *[MIT License](https://opensource.org/licenses/MIT)* 🎉 Enjoy!


<!-- GitHub's Markdown reference links -->
[x-icon]: https://img.shields.io/badge/x-000000?style=for-the-badge&logo=x
[bsky-icon]: https://img.shields.io/badge/BlueSky-00A8E8?style=for-the-badge&logo=bluesky&logoColor=white
[github-icon]: https://img.shields.io/badge/GitHub-100000?style=for-the-badge&logo=github&logoColor=white
[youtube-icon]: https://img.shields.io/badge/YouTube-FF0000?style=for-the-badge&logo=youtube&logoColor=white
