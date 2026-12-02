"""Leitura dos atalhos no menu de agentes no Windows e no macOS."""

import os
import re
import select
import sys

# Bits de KEY_EVENT_RECORD.ControlKeyState.
_ALT = 0x0003
_CONTROL = 0x000C
_SHIFT = 0x0010
_VK_Y = 0x59
_VK_Z = 0x5A
_VIRTUAL_TERMINAL_INPUT = 0x0200
PROMPT = "[S] Sair: "
_MAC_KEYS = re.compile(rb"\x1b\[122(?::[0-9:]+)?;(9|10)(?::([123]))?u")
_PUSH_KEYBOARD_MODE = "\x1b[>1u"
_POP_KEYBOARD_MODE = "\x1b[<u"


def shortcut_for_macos_sequence(sequence: bytes) -> str | None:
    # Modificadores CSI u: Super/Cmd = 8, Shift = 1, mais o deslocamento de 1.
    match = _MAC_KEYS.fullmatch(sequence)
    if match is None or match[2] == b"3":
        return None
    return "r" if match[1] == b"10" else "d"


def shortcut_for_key(virtual_key: int, modifiers: int) -> str | None:
    if not modifiers & _CONTROL or modifiers & _ALT:
        return None
    if virtual_key == _VK_Z:
        return "r" if modifiers & _SHIFT else "d"
    if virtual_key == _VK_Y and not modifiers & _SHIFT:
        return "r"
    return None


def read_windows_menu(can_undo: bool, can_redo: bool) -> str | None:
    """Retorna None se stdin não estiver ligado a um console Windows."""
    try:
        import pywintypes
        import win32console
    except ImportError:
        return None
    try:
        handle = win32console.GetStdHandle(win32console.STD_INPUT_HANDLE)
        original_mode = handle.GetConsoleMode()
    except AttributeError, pywintypes.error:
        return None

    raw_events = original_mode & ~_VIRTUAL_TERMINAL_INPUT
    if raw_events != original_mode:
        handle.SetConsoleMode(raw_events)
    print(PROMPT, end="", flush=True)
    typed = []
    try:
        while True:
            (key,) = handle.ReadConsoleInput(1)
            if key.EventType != win32console.KEY_EVENT or not key.KeyDown:
                continue
            shortcut = shortcut_for_key(key.VirtualKeyCode, key.ControlKeyState)
            if shortcut is not None:
                if (shortcut == "d" and can_undo) or (shortcut == "r" and can_redo):
                    print(flush=True)
                    return shortcut
                continue
            character = key.Char
            if character == "\r":
                print(flush=True)
                return "".join(typed)
            if character == "\b" and typed:
                typed.pop()
                print("\b \b", end="", flush=True)
            elif character == "\x03":
                raise KeyboardInterrupt
            elif character and character.isprintable() and not key.ControlKeyState & _CONTROL:
                typed.append(character)
                print(character, end="", flush=True)
    finally:
        if raw_events != original_mode:
            handle.SetConsoleMode(original_mode)


def _read_escape_sequence(fd: int) -> bytes:
    sequence = bytearray(b"\x1b")
    while len(sequence) < 32 and select.select([fd], [], [], 0.06)[0]:
        char = os.read(fd, 1)
        if not char:
            break
        sequence.extend(char)
        if len(sequence) == 2 and char != b"[":
            break
        if len(sequence) > 2 and 0x40 <= char[0] <= 0x7E:
            break
    return bytes(sequence)


def read_macos_menu(can_undo: bool, can_redo: bool) -> str | None:
    """Lê teclas no modo CSI u de um terminal interativo."""
    import termios

    try:
        fd = sys.stdin.fileno()
        original_mode = termios.tcgetattr(fd)
    except OSError, ValueError:
        return None

    mode = original_mode.copy()
    mode[3] &= ~(termios.ECHO | termios.ICANON | termios.ISIG)
    mode[6] = original_mode[6].copy()
    mode[6][termios.VMIN] = 1
    mode[6][termios.VTIME] = 0
    termios.tcsetattr(fd, termios.TCSANOW, mode)
    try:
        print(_PUSH_KEYBOARD_MODE + PROMPT, end="", flush=True)
        typed = []
        while True:
            key = os.read(fd, 1)
            if not key or key == b"\x04":
                raise EOFError
            if key == b"\x03":
                raise KeyboardInterrupt
            if key == b"\x1b":
                sequence = _read_escape_sequence(fd)
                if sequence == b"\x1b[99;5u":
                    raise KeyboardInterrupt
                if sequence == b"\x1b[100;5u":
                    raise EOFError
                action = shortcut_for_macos_sequence(sequence)
                if (action == "d" and can_undo) or (action == "r" and can_redo):
                    print(flush=True)
                    return action
                continue
            if key in (b"\r", b"\n"):
                print(flush=True)
                return "".join(typed)
            if key in (b"\x7f", b"\b") and typed:
                typed.pop()
                print("\b \b", end="", flush=True)
            elif 0x20 <= key[0] <= 0x7E:
                character = key.decode("ascii")
                typed.append(character)
                print(character, end="", flush=True)
    finally:
        try:
            print(_POP_KEYBOARD_MODE, end="", flush=True)
        finally:
            termios.tcsetattr(fd, termios.TCSANOW, original_mode)
