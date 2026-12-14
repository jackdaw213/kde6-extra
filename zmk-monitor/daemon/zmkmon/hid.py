"""HID usages of ZMK keycode parameters: keyboard page 0x07 and consumer page 0x0C.

A ZMK HID parameter is one 32-bit value. It is the parameter of &kp, &kt, &sk,
&mt, &lt and of the hold-tap behaviors:

    bits  0-15  usage id
    bits 16-23  usage page (0x07 keyboard, 0x0C consumer)
    bits 24-31  implicit modifiers: bit 0 LCTRL, 1 LSHIFT, 2 LALT, 3 LGUI,
                4 RCTRL, 5 RSHIFT, 6 RALT, 7 RGUI (ZMK LC(), LS(), ... wrappers)

The keycode names come from ZMK v0.3.0 dt-bindings/zmk/keys.h. Each usage has one
canonical name (the name the ZMK docs use, or the short name of the repo keymap).
encode() accepts every alias. Shifted symbols such as EXCL are LS(N1) in ZMK.

The module is pure: no I/O, no bus.
"""

import re
from typing import NamedTuple

KEYBOARD_PAGE = 0x07
CONSUMER_PAGE = 0x0C
_PAGES = (KEYBOARD_PAGE, CONSUMER_PAGE)
_LSHIFT = 0x02

_MOD_BIT = {"LC": 0x01, "LS": 0x02, "LA": 0x04, "LG": 0x08, "RC": 0x10, "RS": 0x20, "RA": 0x40, "RG": 0x80}
_MOD_WRAPPER = {bit: name for name, bit in _MOD_BIT.items()}
_MOD_LABEL = {
    0x01: "Ctrl", 0x02: "Shift", 0x04: "Alt", 0x08: "Meta",
    0x10: "RCtrl", 0x20: "RShift", 0x40: "RAlt", 0x80: "RMeta",
}
_WRAPPER_RE = re.compile(r"(LC|LS|LA|LG|RC|RS|RA|RG)\((.*)\)")

# Short display text for canonical names. Other names show their ZMK name.
_LABELS: dict[str, str] = {
    "ENTER": "Enter", "ESC": "Esc", "BSPC": "Bksp", "TAB": "Tab", "SPACE": "Space",
    "CAPS": "Caps", "DEL": "Del", "INS": "Ins", "HOME": "Home", "END": "End",
    "PG_UP": "PgUp", "PG_DN": "PgDn", "PSCRN": "PrtSc", "SLCK": "ScrLk", "PAUSE_BREAK": "Pause",
    "LEFT": "Left", "RIGHT": "Right", "UP": "Up", "DOWN": "Down", "K_CMENU": "Menu",
    "MINUS": "-", "EQUAL": "=", "LBKT": "[", "RBKT": "]", "BSLH": "\\", "SEMI": ";",
    "SQT": "'", "GRAVE": "`", "COMMA": ",", "DOT": ".", "FSLH": "/",
    "EXCL": "!", "AT": "@", "HASH": "#", "DLLR": "$", "PRCNT": "%", "CARET": "^",
    "AMPS": "&", "ASTRK": "*", "LPAR": "(", "RPAR": ")", "UNDER": "_", "PLUS": "+",
    "LBRC": "{", "RBRC": "}", "PIPE": "|", "COLON": ":", "DQT": '"', "TILDE": "~",
    "LT": "<", "GT": ">", "QMARK": "?",
    "LCTRL": "Ctrl", "LSHFT": "Shift", "LALT": "Alt", "LGUI": "Meta",
    "RCTRL": "RCtrl", "RSHFT": "RShift", "RALT": "RAlt", "RGUI": "RMeta",
    "C_PP": "Play/Pause", "C_PLAY": "Play", "C_PAUSE": "Pause", "C_STOP": "Stop",
    "C_NEXT": "Next", "C_PREV": "Prev", "C_MUTE": "Mute", "C_VOL_UP": "Vol+",
    "C_VOL_DN": "Vol-", "C_BRI_UP": "Bri+", "C_BRI_DN": "Bri-", "C_EJECT": "Eject",
    "C_POWER": "Power", "C_SLEEP": "Sleep",
}
_LABELS.update({f"N{digit}": str(digit) for digit in range(1, 10)})
_LABELS["N0"] = "0"
_LABELS.update({f"KP_N{digit}": f"KP {digit}" for digit in range(1, 10)})
_LABELS["KP_N0"] = "KP 0"


class HidError(ValueError):
    """A value or name that is not a known HID keycode."""


class Fields(NamedTuple):
    page: int
    usage: int
    mods: int


class UsageEntry(NamedTuple):
    value: int  # parameter value without modifiers
    name: str  # canonical ZMK name
    label: str  # short display text


def split(param: int) -> Fields:
    """Split a HID parameter into usage page, usage id and implicit modifiers."""
    if not 0 <= param <= 0xFFFFFFFF:
        raise HidError(f"HID parameter {param!r} is outside 32 bits")
    return Fields(page=(param >> 16) & 0xFF, usage=param & 0xFFFF, mods=(param >> 24) & 0xFF)


def join(page: int, usage: int, mods: int = 0) -> int:
    """Build a HID parameter from its three fields."""
    return (mods << 24) | (page << 16) | usage


# Name tables, built once from the ZMK text below. (page, usage, mods) -> canonical name.
_CANONICAL: dict[tuple[int, int, int], str] = {}
# Every accepted name (canonical or alias) -> (page, usage, mods of the name).
_NAME_KEY: dict[str, tuple[int, int, int]] = {}


def _add_table(text: str, page: int, mods: int) -> None:
    for line in text.strip().splitlines():
        usage_text, *names = line.split()
        key = (page, int(usage_text, 16), mods)
        _CANONICAL[key] = names[0]
        for name in names:
            if name in _NAME_KEY:
                raise AssertionError(f"keycode name {name} is defined twice")
            _NAME_KEY[name] = key


def _base_name(fields: Fields) -> tuple[str, int]:
    """Return the name of the usage and the modifiers that the name does not carry."""
    if fields.page not in _PAGES:
        raise HidError(f"usage page 0x{fields.page:02X} has no ZMK keycode name")
    shifted = (fields.page, fields.usage, _LSHIFT)
    if fields.mods & _LSHIFT and shifted in _CANONICAL:
        return _CANONICAL[shifted], fields.mods & ~_LSHIFT
    name = _CANONICAL.get((fields.page, fields.usage, 0))
    if name is None:
        raise HidError(f"usage 0x{fields.usage:02X} on page 0x{fields.page:02X} has no ZMK keycode name")
    return name, fields.mods


def zmk_name(param: int) -> str:
    """ZMK keycode for a HID parameter, for example "ESC" or "LC(C)"."""
    name, rest = _base_name(split(param))
    for bit in sorted(_MOD_WRAPPER):  # the highest bit ends up outermost: LG(LS(S))
        if rest & bit:
            name = f"{_MOD_WRAPPER[bit]}({name})"
    return name


def encode(name: str) -> int:
    """HID parameter for a ZMK keycode such as "ESC", "LC(LEFT)" or "LG(LS(S))"."""
    text = name.strip()
    mods = 0
    match = _WRAPPER_RE.fullmatch(text)
    while match:
        mods |= _MOD_BIT[match.group(1)]
        text = match.group(2).strip()
        match = _WRAPPER_RE.fullmatch(text)
    key = _NAME_KEY.get(text)
    if key is None:
        raise HidError(f"unknown keycode {name!r}")
    page, usage, name_mods = key
    return join(page, usage, mods | name_mods)


def label(param: int) -> str:
    """Short display text, for example "Esc", "Ctrl+C" or "Meta+Shift+S".

    A value that has no ZMK name shows its hex value, so the text is never empty.
    """
    try:
        name, rest = _base_name(split(param))
    except HidError:
        return f"0x{param:08X}"
    parts = [_MOD_LABEL[bit] for bit in sorted(_MOD_LABEL) if rest & bit]
    parts.append(_LABELS.get(name, name))
    return "+".join(parts)


def entries() -> tuple[UsageEntry, ...]:
    """Every usage without modifiers, sorted by parameter value (keyboard first)."""
    found = [
        UsageEntry(join(page, usage), name, _LABELS.get(name, name))
        for (page, usage, mods), name in _CANONICAL.items()
        if mods == 0
    ]
    return tuple(sorted(found))


# --- ZMK v0.3.0 keycode names (generated from keys.h and the ZMK docs list) ---
# One line per usage: hex usage id, canonical name, then the aliases.
_KEYBOARD_NAMES = """
04 A
05 B
06 C
07 D
08 E
09 F
0A G
0B H
0C I
0D J
0E K
0F L
10 M
11 N
12 O
13 P
14 Q
15 R
16 S
17 T
18 U
19 V
1A W
1B X
1C Y
1D Z
1E N1 NUMBER_1
1F N2 NUMBER_2
20 N3 NUMBER_3
21 N4 NUMBER_4
22 N5 NUMBER_5
23 N6 NUMBER_6
24 N7 NUMBER_7
25 N8 NUMBER_8
26 N9 NUMBER_9
27 N0 NUMBER_0
28 ENTER RETURN RET
29 ESC ESCAPE
2A BSPC BACKSPACE
2B TAB
2C SPACE
2D MINUS
2E EQUAL
2F LBKT LEFT_BRACKET
30 RBKT RIGHT_BRACKET
31 BSLH BACKSLASH
32 NUHS NON_US_HASH
33 SEMI SEMICOLON
34 SQT SINGLE_QUOTE APOSTROPHE APOS
35 GRAVE
36 COMMA
37 DOT PERIOD
38 FSLH SLASH
39 CAPS CAPSLOCK CLCK
3A F1
3B F2
3C F3
3D F4
3E F5
3F F6
40 F7
41 F8
42 F9
43 F10
44 F11
45 F12
46 PSCRN PRINTSCREEN
47 SLCK SCROLLLOCK
48 PAUSE_BREAK
49 INS INSERT
4A HOME
4B PG_UP PAGE_UP
4C DEL DELETE
4D END
4E PG_DN PAGE_DOWN
4F RIGHT RIGHT_ARROW
50 LEFT LEFT_ARROW
51 DOWN DOWN_ARROW
52 UP UP_ARROW
53 KP_NUMLOCK KP_NUM KP_NLCK
54 KP_DIVIDE KP_SLASH
55 KP_MULTIPLY KP_ASTERISK
56 KP_MINUS KP_SUBTRACT
57 KP_PLUS
58 KP_ENTER
59 KP_N1 KP_NUMBER_1
5A KP_N2 KP_NUMBER_2
5B KP_N3 KP_NUMBER_3
5C KP_N4 KP_NUMBER_4
5D KP_N5 KP_NUMBER_5
5E KP_N6 KP_NUMBER_6
5F KP_N7 KP_NUMBER_7
60 KP_N8 KP_NUMBER_8
61 KP_N9 KP_NUMBER_9
62 KP_N0 KP_NUMBER_0
63 KP_DOT
64 NON_US_BACKSLASH NON_US_BSLH NUBS
65 K_CMENU K_APPLICATION K_APP K_CONTEXT_MENU
66 K_POWER K_PWR
67 KP_EQUAL
68 F13
69 F14
6A F15
6B F16
6C F17
6D F18
6E F19
6F F20
70 F21
71 F22
72 F23
73 F24
74 K_EXECUTE K_EXEC
75 K_HELP
76 K_MENU
77 K_SELECT
78 K_STOP
79 K_AGAIN K_REDO
7A K_UNDO
7B K_CUT
7C K_COPY
7D K_PASTE
7E K_FIND
7F K_MUTE
80 K_VOLUME_UP K_VOL_UP
81 K_VOLUME_DOWN K_VOL_DN
82 LOCKING_CAPS LCAPS
83 LOCKING_NUM LNLCK
84 LOCKING_SCROLL LSLCK
85 KP_COMMA
86 KP_EQUAL_AS400
87 INTERNATIONAL_1 INT1 INT_RO
88 INTERNATIONAL_2 INT2 INT_KATAKANAHIRAGANA INT_KANA
89 INTERNATIONAL_3 INT3 INT_YEN
8A INTERNATIONAL_4 INT4 INT_HENKAN
8B INTERNATIONAL_5 INT5 INT_MUHENKAN
8C INTERNATIONAL_6 INT6 INT_KPJPCOMMA
8D INTERNATIONAL_7 INT7
8E INTERNATIONAL_8 INT8
8F INTERNATIONAL_9 INT9
90 LANGUAGE_1 LANG1 LANG_HANGEUL
91 LANGUAGE_2 LANG2 LANG_HANJA
92 LANGUAGE_3 LANG3 LANG_KATAKANA
93 LANGUAGE_4 LANG4 LANG_HIRAGANA
94 LANGUAGE_5 LANG5 LANG_ZENKAKUHANKAKU
95 LANGUAGE_6 LANG6
96 LANGUAGE_7 LANG7
97 LANGUAGE_8 LANG8
98 LANGUAGE_9 LANG9
99 ALT_ERASE
9A SYSREQ ATTENTION
9B K_CANCEL
9C CLEAR
9D PRIOR
9E RETURN2 RET2
9F SEPARATOR
A0 OUT
A1 OPER
A2 CLEAR_AGAIN
A3 CRSEL
A4 EXSEL
B6 KP_LEFT_PARENTHESIS KP_LPAR
B7 KP_RIGHT_PARENTHESIS KP_RPAR
D8 KP_CLEAR
E0 LCTRL LEFT_CONTROL
E1 LSHFT LEFT_SHIFT LSHIFT
E2 LALT LEFT_ALT
E3 LGUI LEFT_GUI LEFT_WIN LWIN LEFT_COMMAND LCMD LEFT_META LMETA
E4 RCTRL RIGHT_CONTROL
E5 RSHFT RIGHT_SHIFT RSHIFT
E6 RALT RIGHT_ALT
E7 RGUI RIGHT_GUI RIGHT_WIN RWIN RIGHT_COMMAND RCMD RIGHT_META RMETA
E8 K_PLAY_PAUSE K_PP
E9 K_STOP2
EA K_PREVIOUS K_PREV
EB K_NEXT
EC K_EJECT
ED K_VOLUME_UP2 K_VOL_UP2
EE K_VOLUME_DOWN2 K_VOL_DN2
EF K_MUTE2
F0 K_WWW
F1 K_BACK
F2 K_FORWARD
F3 K_STOP3
F4 K_FIND2
F5 K_SCROLL_UP
F6 K_SCROLL_DOWN
F7 K_EDIT
F8 K_SLEEP
F9 K_LOCK K_SCREENSAVER K_COFFEE
FA K_REFRESH
FB K_CALCULATOR K_CALC
"""

_SHIFTED_NAMES = """
1E EXCL EXCLAMATION
1F AT AT_SIGN
20 HASH POUND
21 DLLR DOLLAR
22 PRCNT PERCENT
23 CARET
24 AMPS AMPERSAND
25 ASTRK ASTERISK STAR
26 LPAR LEFT_PARENTHESIS
27 RPAR RIGHT_PARENTHESIS
2D UNDER UNDERSCORE
2E PLUS
2F LBRC LEFT_BRACE
30 RBRC RIGHT_BRACE
31 PIPE
32 TILDE2
33 COLON
34 DQT DOUBLE_QUOTES
35 TILDE
36 LT LESS_THAN
37 GT GREATER_THAN
38 QMARK QUESTION
53 CLEAR2
64 PIPE2
"""

_CONSUMER_NAMES = """
30 C_POWER C_PWR
31 C_RESET
32 C_SLEEP
34 C_SLEEP_MODE
40 C_MENU
41 C_MENU_PICK C_MENU_SELECT
42 C_MENU_UP
43 C_MENU_DOWN
44 C_MENU_LEFT
45 C_MENU_RIGHT
46 C_MENU_ESCAPE C_MENU_ESC
47 C_MENU_INCREASE C_MENU_INC
48 C_MENU_DECREASE C_MENU_DEC
60 C_DATA_ON_SCREEN
61 C_CAPTIONS C_SUBTITLES
65 C_SNAPSHOT
67 C_PIP
69 C_RED_BUTTON C_RED
6A C_GREEN_BUTTON C_GREEN
6B C_BLUE_BUTTON C_BLUE
6C C_YELLOW_BUTTON C_YELLOW
6D C_ASPECT
6F C_BRI_UP C_BRIGHTNESS_INC C_BRI_INC
70 C_BRI_DN C_BRIGHTNESS_DEC C_BRI_DEC
72 C_BACKLIGHT_TOGGLE C_BKLT_TOG
73 C_BRIGHTNESS_MINIMUM C_BRI_MIN
74 C_BRIGHTNESS_MAXIMUM C_BRI_MAX
75 C_BRIGHTNESS_AUTO C_BRI_AUTO
82 C_MEDIA_STEP C_MODE_STEP
83 C_RECALL_LAST C_CHAN_LAST
88 C_MEDIA_COMPUTER
89 C_MEDIA_TV
8A C_MEDIA_WWW
8B C_MEDIA_DVD
8C C_MEDIA_PHONE
8D C_MEDIA_GUIDE
8E C_MEDIA_VIDEOPHONE
8F C_MEDIA_GAMES
90 C_MEDIA_MESSAGES
91 C_MEDIA_CD
92 C_MEDIA_VCR
93 C_MEDIA_TUNER
94 C_QUIT
95 C_HELP
96 C_MEDIA_TAPE
97 C_MEDIA_CABLE
98 C_MEDIA_SATELLITE
9A C_MEDIA_HOME
9C C_CHANNEL_INC C_CHAN_INC
9D C_CHANNEL_DEC C_CHAN_DEC
A0 C_MEDIA_VCR_PLUS
B0 C_PLAY
B1 C_PAUSE
B2 C_REC C_RECORD
B3 C_FF C_FAST_FORWARD
B4 C_RW C_REWIND
B5 C_NEXT
B6 C_PREV C_PREVIOUS
B7 C_STOP
B8 C_EJECT
B9 C_RANDOM_PLAY C_SHUFFLE
BC C_REPEAT
BF C_SLOW_TRACKING C_SLOW2
CC C_STOP_EJECT
CD C_PP C_PLAY_PAUSE
CF C_VOICE_COMMAND
E2 C_MUTE
E5 C_BASS_BOOST
E9 C_VOL_UP C_VOLUME_UP
EA C_VOL_DN C_VOLUME_DOWN
F5 C_SLOW
173 C_ALTERNATE_AUDIO_INCREMENT C_ALT_AUDIO_INC
183 C_AL_CCC
184 C_AL_WORD
185 C_AL_TEXT_EDITOR
186 C_AL_SPREADSHEET C_AL_SHEET
187 C_AL_GRAPHICS_EDITOR
188 C_AL_PRESENTATION
189 C_AL_DATABASE C_AL_DB
18A C_AL_EMAIL C_AL_MAIL
18B C_AL_NEWS
18C C_AL_VOICEMAIL
18D C_AL_CONTACTS C_AL_ADDRESS_BOOK
18E C_AL_CALENDAR C_AL_CAL
18F C_AL_TASK_MANAGER
190 C_AL_JOURNAL
191 C_AL_FINANCE
192 C_AL_CALCULATOR C_AL_CALC
193 C_AL_AV_CAPTURE_PLAYBACK
194 C_AL_MY_COMPUTER
196 C_AL_WWW
199 C_AL_NETWORK_CHAT C_AL_CHAT
19C C_AL_LOGOFF
19E C_AL_LOCK C_AL_SCREENSAVER C_AL_COFFEE
19F C_AL_CONTROL_PANEL
1A2 C_AL_SELECT_TASK
1A3 C_AL_NEXT_TASK
1A4 C_AL_PREVIOUS_TASK C_AL_PREV_TASK
1A6 C_AL_HELP
1A7 C_AL_DOCUMENTS C_AL_DOCS
1AB C_AL_SPELLCHECK C_AL_SPELL
1AE C_AL_KEYBOARD_LAYOUT
1B1 C_AL_SCREEN_SAVER
1B4 C_AL_FILE_BROWSER C_AL_FILES
1B6 C_AL_IMAGE_BROWSER C_AL_IMAGES
1B7 C_AL_AUDIO_BROWSER C_AL_AUDIO C_AL_MUSIC
1B8 C_AL_MOVIE_BROWSER C_AL_MOVIES
1BC C_AL_INSTANT_MESSAGING C_AL_IM
1BD C_AL_OEM_FEATURES C_AL_TIPS C_AL_TUTORIAL
201 C_AC_NEW
202 C_AC_OPEN
203 C_AC_CLOSE
204 C_AC_EXIT
207 C_AC_SAVE
208 C_AC_PRINT
209 C_AC_PROPERTIES C_AC_PROPS
21A C_AC_UNDO
21B C_AC_COPY
21C C_AC_CUT
21D C_AC_PASTE
21F C_AC_FIND
221 C_AC_SEARCH
222 C_AC_GOTO
223 C_AC_HOME
224 C_AC_BACK
225 C_AC_FORWARD
226 C_AC_STOP
227 C_AC_REFRESH
22A C_AC_BOOKMARKS C_AC_FAVORITES C_AC_FAVOURITES
22D C_AC_ZOOM_IN
22E C_AC_ZOOM_OUT
22F C_AC_ZOOM
232 C_AC_VIEW_TOGGLE
233 C_AC_SCROLL_UP
234 C_AC_SCROLL_DOWN
23D C_AC_EDIT
25F C_AC_CANCEL
269 C_AC_INSERT C_AC_INS
26A C_AC_DEL
279 C_AC_REDO
289 C_AC_REPLY
28B C_AC_FORWARD_MAIL
28C C_AC_SEND
29D C_AC_NEXT_KEYBOARD_LAYOUT_SELECT GLOBE
29F C_AC_DESKTOP_SHOW_ALL_WINDOWS
2A2 C_AC_DESKTOP_SHOW_ALL_APPLICATIONS
2C7 C_KEYBOARD_INPUT_ASSIST_PREVIOUS C_KBIA_PREV
2C8 C_KEYBOARD_INPUT_ASSIST_NEXT C_KBIA_NEXT
2C9 C_KEYBOARD_INPUT_ASSIST_PREVIOUS_GROUP C_KBIA_PREV_GRP
2CA C_KEYBOARD_INPUT_ASSIST_NEXT_GROUP C_KBIA_NEXT_GRP
2CB C_KEYBOARD_INPUT_ASSIST_ACCEPT C_KBIA_ACCEPT
2CC C_KEYBOARD_INPUT_ASSIST_CANCEL C_KBIA_CANCEL
"""

_add_table(_KEYBOARD_NAMES, KEYBOARD_PAGE, 0)
_add_table(_SHIFTED_NAMES, KEYBOARD_PAGE, _LSHIFT)
_add_table(_CONSUMER_NAMES, CONSUMER_PAGE, 0)
