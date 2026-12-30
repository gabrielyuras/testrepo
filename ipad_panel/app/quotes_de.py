"""Daily quote for the wall panel: one per day, in German.

Only authors whose works are in the public domain; translated quotes
(Seneca, Epiktet, Marc Aurel, Laotse, Kierkegaard) follow common German
renderings, whose wording varies slightly between translations.
"""

QUOTES = [
    ("Wo aber Gefahr ist, wächst das Rettende auch.", "Friedrich Hölderlin"),
    ("Haben Sie Geduld gegen alles Ungelöste in Ihrem Herzen.", "Rainer Maria Rilke"),
    ("Wer ein Warum zum Leben hat, erträgt fast jedes Wie.", "Friedrich Nietzsche"),
    ("Nicht die Dinge selbst beunruhigen die Menschen, sondern ihre Urteile über die Dinge.",
     "Epiktet"),
    ("Jeder Tag ist ein kleines Leben.", "Arthur Schopenhauer"),
    ("Im Grunde sind es immer die Verbindungen mit Menschen, die dem Leben seinen Wert geben.",
     "Wilhelm von Humboldt"),
    ("Schläft ein Lied in allen Dingen, die da träumen fort und fort, "
     "und die Welt hebt an zu singen, triffst du nur das Zauberwort.", "Joseph von Eichendorff"),
    ("Nicht weil es schwer ist, wagen wir es nicht, sondern weil wir es nicht wagen, "
     "ist es schwer.", "Seneca"),
    ("Auch der weiteste Weg beginnt mit einem ersten Schritt.", "Laotse"),
    ("Die Erinnerung ist das einzige Paradies, aus welchem wir nicht vertrieben werden können.",
     "Jean Paul"),
    ("Das Glück deines Lebens hängt von der Beschaffenheit deiner Gedanken ab.", "Marc Aurel"),
    ("Wo gehn wir denn hin? Immer nach Hause.", "Novalis"),
    ("Edel sei der Mensch, hilfreich und gut!", "Johann Wolfgang von Goethe"),
    ("Ernst ist das Leben, heiter ist die Kunst.", "Friedrich Schiller"),
    ("Das Leben kann nur rückwärts verstanden, aber nur vorwärts gelebt werden.",
     "Søren Kierkegaard"),
    ("Komm! ins Offene, Freund!", "Friedrich Hölderlin"),
    ("Die Zukunft betritt uns, um sich in uns zu verwandeln, lange bevor sie geschieht.",
     "Rainer Maria Rilke"),
    ("Es ist nicht wenig Zeit, die wir haben, sondern es ist viel Zeit, die wir nicht nutzen.",
     "Seneca"),
    ("Es ist der Geist, der sich den Körper baut.", "Friedrich Schiller"),
    ("Lass dir alles geschehn: Schönheit und Schrecken. Man muss nur gehn: "
     "Kein Gefühl ist das fernste.", "Rainer Maria Rilke"),
    ("Solange man lebt, sollte man lernen, wie man leben soll.", "Seneca"),
]


def quote_for(day):
    """The same quote all day long; `day` is a date in the panel's time zone."""
    text, author = QUOTES[day.toordinal() % len(QUOTES)]
    return {"text": text, "author": author}
