"""Context-sensitive HELP."""

from __future__ import annotations

from ...term.canvas import LIGHTCYAN, WHITE, YELLOW, wrap
from ..kit import BACK, Nav, Screen, pager
from ..session import Session

COMMANDS = """\
COMMANDS (shown along the bottom of every screen)
  N  NEXT   next page of the screen you are on
  B  BACK   return to the previous screen (also ESC)
  M  MENU   the service directory
  J  JUMP   go anywhere by typing a JUMP word (also F6)
  H  HELP   this help (also ? or F1)
  P  PATH   visit the next place on your personal PATH list
  L  LOOK   open the advertisement shown on the screen
  E  EXIT   sign off (also X)
  HOME      return to Today's Highlights

Choose numbered items by typing the number (then ENTER if there are ten or more),
or move the highlight with the arrow keys and press ENTER. Ctrl-L redraws the screen.
"""

TOPICS = {
    "general": "Every page has a JUMP word, shown at the lower right. Press J and type it to come straight "
               "back later. The JUMP INDEX lists them all.",
    "highlights": "TODAY'S HIGHLIGHTS is the front page. It brings together the latest headlines, your local "
                  "weather, a recent score, the markets, an active discussion, the featured game and your mail. "
                  "It refreshes itself every minute while you are on it. Choose any line by number.",
    "menu": "The SERVICE DIRECTORY lists every major area of the service.",
    "jump": "JUMP words take you directly to a page. Press J, type the word and press ENTER. You only need the "
            "first few letters if they are unique.",
    "news": "News comes from the sources credited on each story. Only the headline and the summary that the "
            "publisher includes in its feed are shown, with a link to the full story. 'NOT CURRENT' means a "
            "source has not answered recently and you are reading the last stories received.",
    "historical": "HISTORICAL MODE sets the service date back to the simulated year. Its news desk carries "
                  "retrospectives of real 1990 events written for this project (not archival copy), and its "
                  "announcements and advertisements are fictional period pieces. Change modes with JUMP: MODE.",
    "weather": "Weather shows current observations and the official forecast for your location: the National "
               "Weather Service for US locations and Open-Meteo elsewhere. The source and observation time are "
               "always shown. Look up any ZIP code or city, and save places you check often.",
    "sports": "Scores and schedules come from TheSportsDB. On the free data tier only a sample of games is "
              "available and there are no live scores; the screen says so. Scores are never estimated.",
    "finance": "Currency rates are the European Central Bank's daily reference rates. Stock quotes appear only "
               "if the operator has configured a market data key; their time and source are always shown and "
               "they may be delayed. Nothing here is investment advice.",
    "mail": "The MESSAGE CENTER delivers mail between members of this service. Address messages to member IDs "
            "(up to five per message). In the editor, press ESC when you are done to send, save a draft or "
            "abandon the message.",
    "boards": "BULLETIN BOARDS hold public discussions. Every note gets a number on its board. Topics marked * "
              "have notes you have not read. Moderators may close topics or remove notes that break the rules.",
    "shop": "SHOPPING is a SIMULATION of a 1990 mail-order mall. Every product and price is fictional. Orders "
            "are recorded in your history but nothing is charged, shipped or collected.",
    "games": "Scores from members' games appear on the HIGH SCORES boards (JUMP: SCOREBOARD).",
    "maze": "In THE MIDNIGHT LABYRINTH, walk with the arrow keys or W A S D. The golden door is the exit. "
            "C shows the parts of the map you have walked, at a cost of 10 steps.",
    "checkers": "Type moves as squares, e.g. c3-d4. For a multiple jump type every square: c3-e5-c7. Captures "
                "are required. A piece reaching the far row becomes a king (K) and can move both ways.",
    "ads": "Advertisements are fictional period pieces or notices about this service. Press L (LOOK) to read "
           "more. The service keeps only a total count of LOOKs per ad - nothing about who looked.",
    "member": "MEMBER SERVICES lets you change your password, display name, location, terminal settings, "
              "information mode and PATH list, and see your recent sign-ons.",
    "sysop": "SYSOP FUNCTIONS are available only to system operators. Every action is recorded in the audit log.",
}


class HelpScreen(Screen):
    title = "HELP"
    show_ad = False

    def __init__(self, topic: str = "general") -> None:
        self.topic = topic

    async def run(self, s: Session) -> Nav:
        lines = [(f"HELP: {self.topic.upper()}", YELLOW)]
        lines += [(ln, WHITE) for ln in wrap(TOPICS.get(self.topic, TOPICS["general"]), 74)]
        lines.append(("", WHITE))
        lines += [(ln, LIGHTCYAN if i else YELLOW) for i, ln in enumerate(COMMANDS.splitlines())]
        nav = await pager(s, self.title, lines, ad=False)
        return nav if isinstance(nav, Nav) and nav.kind != "help" else BACK
