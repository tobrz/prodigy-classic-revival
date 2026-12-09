# Historical accuracy

This project reinterprets the Prodigy online service as it was around 1988–1992. This document keeps
three things apart: what is **documented** (with sources), what is **commonly recalled** but not
verified, and what is **design interpretation** done for this project. Corrections with sources are
welcome; see [CONTRIBUTING.md](CONTRIBUTING.md).

## Sources consulted

- B. Edwards, "This Old Tech: Exploring the lost world of Prodigy, one screen at a time", *PCWorld*.
  [link](https://www.pcworld.com/article/419660/this-old-tech-exploring-the-lost-world-of-prodigy-one-screen-at-a-time.html)
- "Prodigy (online service)", *Wikipedia*. [link](https://en.wikipedia.org/wiki/Prodigy_(online_service))
- "MadMaze", *Wikipedia*. [link](https://en.wikipedia.org/wiki/MadMaze)
- The Prodigy demo disk preserved by the Internet Archive.
  [link](https://archive.org/details/prodigydemo_SoftwareLibrary)
- The WinWorld Prodigy client archive. [link](https://winworldpc.com/product/prodigy)

The archived software was used only as a visual reference. Nothing from it (code, graphics, text,
fonts) is in this repository.

## Documented facts

| Fact | Source |
|---|---|
| Founded on 13 February 1984 as **Trintex**, a joint venture of CBS, IBM and Sears; CBS left in 1986 | Wikipedia |
| Launched regionally in 1988 (Atlanta, Hartford, San Francisco); launched nationally on 6 September 1990 | Wikipedia |
| Screens were drawn by Prodigy's own client software as **NAPLPS** color vector graphics, not as text | Wikipedia; PCWorld (describes the vector graphics) |
| Advertising was part of the design from the start; ad banners ran across the **bottom** of many screens, and choosing one (with **LOOK**) opened a page about the offer | Wikipedia; PCWorld |
| **NEXT** appeared on the bottom toolbar | PCWorld |
| **Highlights** was the front page, with national headlines, service announcements and ads | PCWorld |
| A blinking indicator in a corner signaled **new mail** | PCWorld |
| Members signed on with an ID and a password | PCWorld |
| Services included news, weather, sports, shopping, games, moderated bulletin boards, electronic mail, an encyclopedia, travel booking, banking and brokerage | Wikipedia; PCWorld |
| Flat-rate pricing (from $9.95/month in the period described). From January 1991, 30 personal messages a month were included and extra messages cost 25¢ each; this was later rescinded. | Wikipedia |
| About 465,000 subscribers in 1990 | Wikipedia |
| **MadMaze** was designed by Eric Goldberg and developed by Greg Costikyan in 1989; it was Prodigy's best-known game and the first online game with over a million players | Wikipedia (MadMaze); PCWorld |
| "Prodigy Classic" ended on 1 October 1999, because its software was not Y2K-ready | Wikipedia |

## Commonly recalled, not independently verified

These are widely remembered by former members, and this project uses them, but none of the sources
above confirm them. Treat them as reasonable reconstructions.

| Detail | How it is used here |
|---|---|
| Member IDs looked like **four letters, two digits, one letter** (e.g. `ABCD12A`) | New members get an ID in this format, seeded from their name |
| The full command bar was **NEXT, BACK, MENU, JUMP, HELP, PATH, LOOK, EXIT** | Used verbatim as the bottom command bar |
| **JUMP** went straight to an area by typing a word; **PATH** stepped through a member's own list of favorite places | Implemented as JUMP words and a per-member PATH list |
| Menus were numbered, and pages had a title strip | Numbered menus and a title bar on every screen |

## Design interpretation

### The graphical browser client

The original client drew pages from NAPLPS, a vector and text description of a 4:3 screen that the
PC rendered at whatever resolution its display adapter had (CGA, EGA, VGA, Hercules). There is no
single "Prodigy resolution" to copy, so this project does not claim one.

- **Canvas.** A fixed 640×480 logical screen keeps the 4:3 proportion and is a common resolution
  of the period. On desktops it is scaled by whole numbers (2×, 3×) so pixels stay sharp. On phones
  it is fitted to the screen width, keeping the proportion rather than redesigning the layout.
- **Palette.** The 16-color IBM EGA palette, which NAPLPS pages on PC displays were limited to in
  practice. Color assignments (cyan title bar, blue pages, yellow highlights, gray beveled command
  buttons) are design choices that evoke the service, not measurements of particular screens.
- **Layout.** A title bar with the page name, the time and a NEW MAIL indicator; a page area; an
  advertising band across the lower part of the screen; and a command bar with NEXT, BACK, MENU,
  JUMP, HELP, PATH, LOOK and EXIT. The documented elements are bottom-of-screen advertising,
  toolbar navigation, JUMP words and the Highlights front page (see *Documented facts*). Their exact
  placement and proportions here are an interpretation.
- **Artwork.** Every picture (weather icons, section icons, ad illustrations, product pictures,
  playing cards, the sign-on emblem, the maze view) is drawn procedurally for this project on a
  `<canvas>` in the EGA palette. Nothing was traced or extracted from screenshots, and no Prodigy
  logo is used.
- **Typography.** The original drew its own NAPLPS text. The client uses the browser's standard
  sans-serif and monospace fonts, in bold capitals for titles, so no font files are distributed.
- **Mouse and keyboard.** The original was driven mainly by keyboard, with mouse support in later
  versions. Both work here: click any choice or button, or use digits, command letters, arrows,
  Enter and ESC.
- **Transitions.** Short "connecting" steps at sign-on (under a second in total) recall the
  dial-up sequence without artificial waits. Pages replace each other at once, with no modern
  animation.

### The ANSI terminal

Standard Telnet and SSH clients can't run Prodigy's graphical protocol, so the terminal version is a
text-mode interpretation:

- **Layout.** An 80×25 ANSI screen: a cyan title bar with the page name, the time and a blinking
  NEW MAIL notice; a blue page area; a three-line color ad panel; a prompt line; and the command bar
  with its first letters highlighted. Sizes and colors are chosen to *evoke* the original in a
  16-color text palette, not to reproduce its pixels.
- **Colors.** Blue page backgrounds with yellow and white text are a common memory of the service
  and suit a CGA/EGA palette, but they are an aesthetic choice, not a measured reproduction.
- **Today's Highlights** follows the documented idea (front page: headlines, announcements, ads, a
  mail notice) and adds weather, a score, rates and a featured discussion.
- **Advertisements, products and companies** are fictional, written for this project in a period
  style. No real advertisement was copied.
- **The Midnight Labyrinth** is an original maze game, inspired only by the general idea of an
  online first-person maze adventure. It shares no maps, text, art, puzzles or names with MadMaze.
- **Games** (trivia, hangman, word scramble, blackjack, checkers, a daily challenge) are generic
  games with original content.
- **Board names** are chosen for today's hobbyists (vintage computing, amateur radio and so on) and
  are not Prodigy's original list.
- **Message Center** is this project's name for the mail area.

## Live mode compared with 1990

Live mode shows current information through the period interface. The data sources (RSS feeds,
National Weather Service, Open-Meteo, TheSportsDB, ECB rates, optional stock APIs) are modern and
are named on screen. The original service's content came from its own editorial staff and partners.

## Historical mode

Historical mode shifts the year shown to 1990 (configurable). It shows:

- **Retrospectives**: short summaries, written for this project, of real events from that year,
  each clearly labelled as a retrospective and not an archival article. They are not reproductions
  of period news stories.
- **Period-style announcements**: fictional, and labelled *fictional*.
- The same fictional ads and simulated catalog as live mode.

No archival Prodigy content is presented as authentic, because none is included.

## Known differences from the original

- The browser client draws original pixel art on a canvas rather than rendering NAPLPS; the
  terminal uses text characters and is keyboard-only.
- One member can be signed on in a browser and a terminal at the same time.
- Free, unmetered service, with no Core/Plus distinction and no per-message mail fees.
- Mail between members of this instance only; no gateway to the Internet.
- Shopping is a clearly labelled simulation. No banking, brokerage or travel booking.
- No original editorial content, encyclopedia or syndicated columns.
