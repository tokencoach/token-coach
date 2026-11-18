# Token saving by kind of work

The same bill shows up in different clothes depending on what people use Claude
for. This page maps each kind of work to the techniques that pay most for it.
`/token-coach:cto work` estimates your own split from your prompts on this
machine and shows the matching techniques. All figures are from Anthropic's
documentation, read 2026-11-19.

## Code

Covered by most of the library: plan mode, subagents for exploration, code
intelligence, verification first, clearing between tasks, caching.

## Documents (legal, finance, policy, research papers)

- **A PDF page is billed twice.** Each page is sent as extracted text (typically
  1,500 to 3,000 tokens) and as an image (up to 1,568 visual tokens). A
  100-page contract can pass 300,000 tokens before the first question.
  Extract the text when layout and charts do not matter, send only the pages
  you need, and cache the document when you ask several questions.
  Source: platform.claude.com/docs/en/build-with-claude/pdf-support
- **Citations instead of quotes.** With citations on, the quoted text comes back
  in `cited_text`, which is not counted as output tokens, nor as input when
  sent back. It cannot be combined with structured outputs.
  Source: platform.claude.com/docs/en/build-with-claude/citations

## Data and analysis

- **Show the shape, let code read the rest.** Schema plus five to ten rows and
  the question; point Claude Code at the file, or use the code execution tool
  through the API. Code execution is free when web search or web fetch is in
  the same request; otherwise 1,550 free hours a month per organisation, then
  $0.05 per container hour.
  Source: platform.claude.com/docs/en/agents-and-tools/tool-use/code-execution-tool

## Writing and content

- **Ask for the changed part.** Output costs five times input on every current
  model. Ask for the replacement paragraph or a diff, and say "leave the rest".
  Source: platform.claude.com/docs/en/about-claude/pricing

## Research and the web

- **Web search:** $10 per 1,000 searches plus the results as input tokens, which
  are counted again on later turns. A failed search is not billed. Cap with
  `max_uses`, restrict domains, fetch a known URL instead of searching.
- **Web fetch:** no fee beyond tokens; set `max_content_tokens`.
  Sources: platform.claude.com/docs/en/agents-and-tools/tool-use/web-search-tool,
  .../web-fetch-tool

## Images, design and screen automation

- **Visual tokens:** one per 28x28 pixel patch, `ceil(w/28) x ceil(h/28)`.
  Claude 4.7 and later models read up to 2,576 px on the long edge and 4,784
  visual tokens per image; other models 1,568 px and 1,568 tokens. A 1920x1080
  screenshot is about 2,691 tokens on the high-resolution tier. Downscale and
  crop before sending. Screenshots returned to computer use are rejected, not
  shrunk, when oversized.
  Source: platform.claude.com/docs/en/build-with-claude/vision

## Repeated jobs (classify, extract, tag, grade)

- **Count first, it is free.** The token counting endpoint has no charge and its
  own rate limit. Models from Opus 4.7 on use a tokenizer that produces up to
  about 35% more tokens for the same text, so recount after a model change.
  Source: platform.claude.com/docs/en/build-with-claude/token-counting
- **Then price it:** `/token-coach:cto job --preset classify --items 20000`
  (presets: classify, extract, summarize, translate, reply, write, grade). The
  preset sizes are typical, not yours; replace them with your counted numbers.
- Batch for half price, cache the shared instructions, pick the cheapest model
  that passes a check on 50 to 100 labelled items, ask for structured output.
- **Haiku 5.5 over 100K tokens:** a request whose prompt passes 100,000 tokens is
  billed at $0.50 / $2.50 instead of $0.10 / $0.50. Keep each request short.

## Regulated data

- **Data residency:** `inference_geo: "us"` multiplies every price by 1.1 on
  Claude 4.6 and later models. Set it per request for the data that needs it.
  Source: platform.claude.com/docs/en/about-claude/pricing
