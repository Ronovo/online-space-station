"""Small grammar helpers for the game's text."""


def with_article(name):
    """'a tomato', 'an Old Fashioned': name after its indefinite article."""
    return f"{'an' if name[0].lower() in 'aeiou' else 'a'} {name}"


def counted(count, noun):
    """'1 share', '3 shares': count with its noun, plural unless the count is one."""
    return f"{count} {noun}{'' if count == 1 else 's'}"


def capitalized(text):
    """text with its first letter upper case, for a name that starts a sentence."""
    return text[:1].upper() + text[1:]
