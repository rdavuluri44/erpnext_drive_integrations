namespace Wc.Core;

public enum KeyAction
{
    /// <summary>Not ours: the page gets it, and the engine may act on it afterwards (copy, print, find, zoom, reload).</summary>
    Default,
    /// <summary>The page gets it and the engine never does.</summary>
    PageOnly,
    NextApp, NextTab, PreviousTab, Home,
}

/// <summary>
/// Who gets a key. It only ever sees keys that Windows has already given to our own window: there is no keyboard hook,
/// so Alt+Tab, the Windows key, Ctrl+Alt+Del and Win+L never come here.
/// </summary>
public static class KeyRouter
{
    public const int Tab = 0x09, Escape = 0x1B, PageUp = 0x21, PageDown = 0x22, Home = 0x24, Delete = 0x2E,
        F4 = 0x73, F6 = 0x75, F11 = 0x7A, F12 = 0x7B;

    public static KeyAction Route(int key, bool ctrl, bool alt, bool shift)
    {
        // Ctrl+Alt is AltGr on many keyboards: it types characters.
        if (ctrl && alt) return KeyAction.Default;
        if (ctrl)
        {
            switch (key)
            {
                case Tab: return shift ? KeyAction.PageOnly : KeyAction.NextApp;
                case PageDown when !shift: return KeyAction.NextTab;
                case PageUp when !shift: return KeyAction.PreviousTab;
                case F4: return KeyAction.PageOnly;
                case Delete when shift: return KeyAction.PageOnly;      // the browser's "clear data"
                case >= '1' and <= '9': return KeyAction.PageOnly;      // the browser's "go to tab 1 to 9"
                // The browser's new window, tab, close, history, downloads, bookmark, address box, source, open and save.
                // A page may want any of them: Ctrl+S saves in the Desk.
                case 'N' or 'T' or 'W' or 'H' or 'J' or 'D' or 'L' or 'K' or 'E' or 'U' or 'O' or 'S': return KeyAction.PageOnly;
                // With Shift: tab search, bookmarks bar, developer tools, profiles.
                case 'A' or 'B' or 'C' or 'I' or 'M' when shift: return KeyAction.PageOnly;
                default: return KeyAction.Default;
            }
        }
        if (alt)
        {
            if (key == Home && !shift) return KeyAction.Home;
            // Alt+PageUp / Alt+PageDown are the editor's (sheets): Default, untouched.
            return key is 'D' or 'E' or 'F' ? KeyAction.PageOnly : KeyAction.Default;    // the browser's address box and menu
        }
        return key is F6 or F11 or F12 || (shift && key == Escape) ? KeyAction.PageOnly : KeyAction.Default;
    }

    /// <summary>The names a web page expects for a key that is passed on to it: (key, code).</summary>
    public static (string Key, string Code) Names(int key, bool shift) => key switch
    {
        >= 'A' and <= 'Z' => (((char)(shift ? key : key + 32)).ToString(), "Key" + (char)key),
        >= '0' and <= '9' => (((char)key).ToString(), "Digit" + (char)key),
        >= 0x70 and <= 0x7B => ("F" + (key - 0x6F), "F" + (key - 0x6F)),
        Tab => ("Tab", "Tab"),
        Delete => ("Delete", "Delete"),
        Escape => ("Escape", "Escape"),
        _ => ("Unidentified", ""),
    };
}
