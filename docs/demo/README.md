# The demo, recorded

[`demo.mp4`](demo.mp4) is the [ten-minute walk](../try-it.md) through the
hosted demo, recorded from it and cut to about a minute and a half.
[`poster.png`](poster.png) is one still from it and
[`preview.gif`](preview.gif) a small silent loop, for pages that cannot
play a video.

## What it shows

| | Scene | What is on screen |
|---|---|---|
| 1 | One template | Coder's Templates page, signed in as an invited member |
| 2 | Say what the workspace is for | The create form: a name, a $3 daily budget, Autonomous, the Whitelabel plan, a brand |
| 3 | Coder builds it | The build, then the workspace page: every tool a button, the live row under them |
| 4 | Nobody is attached | The same page while three agents take a ticket each |
| 5 | The Report | The verdict, then each ticket: who delivered it, on which model, how long, for how much |
| 6 | The product | LibreChat opened from the Report, signed in, under the brand the agents gave it |
| 7 | Ask for a change | A request typed in plain words; the harness writes the check first |
| 8 | The proof | The product a minute later, then the workspace's bill and what its boundary refused |

## What is real

Everything. The browser is a real one on the real deployment; the workspace
is created by the click in the video; the agents' work, the verdicts and the
bill are whatever happened in that take. Two things are edited, and both are
visible:

- **Waits are sped up**, never cut out or replaced. A scene that ran faster
  than life says so in its caption strip (for example "24× speed").
- **Captions** sit in a strip under the page, so a caption never covers
  what it describes.

Nothing secret is on screen. The browser is signed in with an API token set
as a cookie, so no password is typed; the Report covers the product's own
password until someone presses "show", and the recorder does not.

## Record it again

```bash
# an API token of the account that stars in the video (a member is enough), and its name
export DEMO_SESSION_TOKEN=… DEMO_USERNAME=…
make demo-take       # about eight minutes: drives the browser, keeps every frame and a timeline
make demo-render     # demo.mp4, poster.png and preview.gif from that take (needs ffmpeg)
```

[`record.py`](record.py) is the whole recorder. `take` saves the browser's
own screencast (a frame whenever the page changes, each with its time) and a
timeline of scenes, each with a caption and a speed. `render` plays every
frame for as long as it was really on screen, divided by its scene's speed.
The frames and the timeline stay in the gitignored `work/demo/`, so a take
can be rendered again with different captions without recording again.

Before publishing a take, look at it: an error page, a toast over the
content, or anything that should not be on screen means record again, not
edit around it. The workspace the take creates is left running; delete it
afterwards.

It needs a Chromium that Playwright can drive (`uv run --with playwright==1.66.0
playwright install chromium`, the version the recorder pins, or point
`DEMO_CHROMIUM` at one).
