"""European Portuguese for the fixed phrases that Race Control uses.

A message is translated only when every word of it is understood. Otherwise the original is kept,
because half a translation of an instruction is worse than none.
"""
import re

TYPES = {
    "race control": "Direção de Corrida",
    "race director": "Diretor de Corrida",
    "race director report": "Relatório do Diretor de Corrida",
    "penalty notice": "Aviso de penalização",
    "timing": "Cronometragem",
    "timing message": "Mensagem da cronometragem",
}
SUBJECTS = {
    "fcy": "FCY",
    "end of fcy": "fim do FCY",
    "sc and fcy procedures": "procedimentos de Safety Car e FCY",
    "safety car procedures": "procedimentos de Safety Car",
    "starting procedures": "procedimentos de partida",
    "start": "partida", "the start": "partida", "race start": "partida",
    "pit stop times": "tempos de paragem nas boxes",
    "speed during red flag": "velocidade sob bandeira vermelha",
    "speed under fcy": "velocidade sob FCY", "fcy speed": "velocidade sob FCY",
}
REASONS = {
    "track limits": "limites de pista",
    "repeated track limits": "limites de pista repetidos",
    "abuse of track limits": "abuso dos limites de pista",
    "speeding in the pit lane": "excesso de velocidade na via das boxes",
    "speeding in pit lane": "excesso de velocidade na via das boxes",
    "speeding under fcy": "excesso de velocidade sob FCY",
    "overtaking under yellow": "ultrapassagem sob bandeira amarela",
    "overtaking under fcy": "ultrapassagem sob FCY",
    "causing a collision": "provocar uma colisão",
    "unsafe release": "saída perigosa das boxes",
}
EVENTS = {
    "formation lap": "a volta de formação", "the formation lap": "a volta de formação",
    "session": "a sessão", "the session": "a sessão", "race": "a corrida", "the race": "a corrida",
}
UNITS = {"min": "min", "sec": "s"}

TIME = r"\d{1,2}:\d\d(?::\d\d)?"
TURN = r"(?:turn |t)\d+[a-z]?"
PLACE = rf"{TURN}(?:(?:, ?| ?- ?| to | and )(?:{TURN}|\d+))*|sc line \d"
CARS = r"cars? #?\d+(?:(?: ?- ?|, ?| and | & )#?\d+)*"
GROUP = r"(?:gt|lmp ?\d?)(?: and (?:gt|lmp ?\d?))*"
SESSION = rf"free practice(?: \d)?|(?:{GROUP} )?qualifying(?: {GROUP})?|(?:the )?formation lap|(?:the )?session|(?:the )?race"


def first_upper(text):
    return text[:1].upper() + text[1:]


def place(text):
    text = re.sub(r"(?i)\bturn (?=\d)|\bt(?=\d)", "", text)
    if text.lower().startswith("sc line"):
        return "na linha de Safety Car " + text.split()[-1]
    many = re.search(r"\D\d|\d\D+\d", text)
    text = re.sub(r"(?i) to | ?- ?", " a ", re.sub(r"(?i) and ", " e ", text))
    return f"nas curvas {text}" if many else f"na curva {text}"


def cars(text):
    numbers = re.findall(r"\d+", text)
    listed = ", ".join(f"#{number}" for number in numbers[:-1])
    return f"Carros {listed} e #{numbers[-1]}" if listed else f"Carro #{numbers[0]}"


def plural(text):
    return "s" if text.lower().startswith("cars") else ""


def event(text):
    """A session with its article, such as "a qualificação GT"."""
    text = text.lower()
    if text in EVENTS:
        return EVENTS[text]
    if text.startswith("free practice"):
        return "o treino livre" + text.removeprefix("free practice")
    group = re.sub(r"\s*qualifying\s*", "", text).replace(" and ", " e ").upper().replace(" E ", " e ")
    return f"a qualificação {group}".strip()


def subject(text):
    incident = re.fullmatch(rf"(?i)incident at ({PLACE})", text)
    return "incidente " + place(incident[1]) if incident else SUBJECTS.get(text.lower())


def reason(text):
    return REASONS.get(text.lower())


def unit(text):
    return UNITS[text[:3].lower()]


def left(match):
    number, word = int(match["n"]), match["unit"]
    minutes = unit(word) == "min"
    return f"{'Falta' if number == 1 else 'Faltam'} {number} {'minuto' if minutes else 'segundo'}{'' if number == 1 else 's'}"


def closed(word):
    return "fechada" if word.lower().startswith("close") else "aberta"


COUNT = r"(?P<n>\d+) (?P<unit>min(?:ute)?s?|sec(?:ond)?s?)"
AT = rf"(?: at (?P<at>{TIME}))?"


def at(match):
    return f" às {match['at']}" if match["at"] else ""


def need(value, text):
    """Keep the original message when a part of it has no translation."""
    return value and text.format(value)


PHRASES = {
    "red flag": "Bandeira vermelha", "green flag": "Bandeira verde", "yellow flag": "Bandeira amarela",
    "chequered flag": "Bandeira de xadrez", "final lap": "Última volta", "race start": "Partida da corrida",
    "end of session": "Fim da sessão", "session will end with fcy": "A sessão vai terminar sob FCY",
    "green flag, start of formation": "Bandeira verde, início da formação",
    "green flag. racing resumes": "Bandeira verde. A corrida recomeça",
    "green flag. practice replay started": "Bandeira verde. Início da repetição de treino",
    "chequered flag. practice replay complete": "Bandeira de xadrez. Fim da repetição de treino",
    "start of formation lap": "Início da volta de formação",
    "safety car in this lap": "O Safety Car entra nas boxes nesta volta",
    "all cars speed up to catch sc": "Todos os carros devem acelerar para alcançar o Safety Car",
    "all cars to grid formation": "Todos os carros em formação de grelha",
    "prepare for pass around": "Preparar para a passagem dos carros à frente do Safety Car",
    "start the pass around": "Início da passagem dos carros à frente do Safety Car",
    "rear rain lights may turn off": "As luzes traseiras de chuva podem ser desligadas",
    "wet track declared": "Pista declarada molhada", "wet track is declared": "Pista declarada molhada",
    "wet track is declared, please have the rear rain lights on when going on track":
        "Pista declarada molhada. Ligar as luzes traseiras de chuva ao entrar em pista",
    "pit exit will open on short call": "A saída das boxes vai abrir com pouco aviso",
    "session will restart on a short call": "A sessão vai recomeçar com pouco aviso",
    "concering the start no further action after investigation": "Partida: sem mais ação após investigação",
    "concerning the start no further action after investigation": "Partida: sem mais ação após investigação",
}
PHRASES["prepare for the pass around"] = PHRASES["prepare for pass around"]

RULES = [(re.compile(pattern, re.I), build) for pattern, build in (
    (r"(?P<what>safety car|sc|fcy|vsc) deployed",
     lambda m: "Safety Car em pista" if m["what"].lower() in ("sc", "safety car") else f"{m['what'].upper()} ativado"),
    (r"(?:safety car|sc) inst(?:r)?ucted to go full speed", lambda m: "Safety Car com ordem para andar à velocidade máxima"),
    (rf"fcy will end{AT}", lambda m: "O FCY vai terminar" + at(m)),
    (rf"prepare for fcy{AT}", lambda m: "Preparar para FCY" + at(m)),
    (rf"(?P<kind>double yellow|yellow flag|debris on track) at (?P<where>{PLACE})", lambda m: {
        "double yellow": "Bandeira amarela dupla", "yellow flag": "Bandeira amarela", "debris on track": "Detritos na pista",
    }[m["kind"].lower()] + " " + place(m["where"])),
    (r"(?P<what>.+?) under investigation", lambda m: need(subject(m["what"]), "Sob investigação: {}")),
    (r"(?:conc\w+ )?(?P<what>.+?) ?: ?nfa", lambda m: need(subject(m["what"]), "Sem mais ação: {}")),
    (rf"pit (?P<what>entry|exit|lane) (?:is )?(?:now )?(?P<state>open(?:ed)?|closed?){AT}", lambda m:
        {"entry": "Entrada das boxes", "exit": "Saída das boxes", "lane": "Via das boxes"}[m["what"].lower()]
        + " " + closed(m["state"]) + at(m)),
    (rf"pit lane (?:is )?open for (?P<what>{SESSION})", lambda m: f"Via das boxes aberta para {event(m['what'])}"),
    (rf"pit (?P<what>exit|lane) will open at (?P<at>{TIME})(?: and will be closed at (?P<end>{TIME}))?", lambda m:
        f"A {'saída' if m['what'].lower() == 'exit' else 'via'} das boxes abre às {m['at']}"
        + (f" e fecha às {m['end']}" if m["end"] else "")),
    (rf"pit exit (?:is )?(?:now )?open(?:ed)?{AT}(?: and| -) will (?:be closed|close) at (?P<end>{TIME})",
     lambda m: f"Saída das boxes aberta{at(m)}, fecha às {m['end']}"),
    (rf"pit exit closes in (?P<n>\d+) minutes?{AT}", lambda m:
        f"A saída das boxes fecha dentro de {m['n']} {'minuto' if m['n'] == '1' else 'minutos'}"
        + (f", às {m['at']}" if m["at"] else "")),
    (r"pit window (?:is )?(?P<state>open|closed)", lambda m: f"Janela de paragem {closed(m['state'])}"),
    (rf"pit window open from (?P<a>{TIME}) until (?P<b>{TIME})",
     lambda m: f"Janela de paragem aberta das {m['a']} às {m['b']}"),
    (rf"{COUNT} to open pit exit", lambda m: f"{left(m)} para abrir a saída das boxes"),
    (rf"{COUNT} (?:to start|to the start of|until start of) (?P<what>{SESSION})(?P<clear>, please clear the grid)?",
     lambda m: f"{left(m)} para começar {event(m['what'])}" + (". Libertar a grelha" if m["clear"] else "")),
    (rf"(?P<what>{SESSION}) will (?P<verb>start|restart|end)(?P<punctual> on time)? at (?P<at>{TIME})", lambda m:
        first_upper(event(m["what"])) + {"start": " começa", "restart": " recomeça", "end": " termina"}[m["verb"].lower()]
        + (" à hora prevista," if m["punctual"] else "") + f" às {m['at']}"),
    (rf"(?P<what>{SESSION}) will be delayed to (?P<at>{TIME})", lambda m: f"{first_upper(event(m['what']))} foi adiada para as {m['at']}"
     if event(m["what"]).startswith("a ") else f"{first_upper(event(m['what']))} foi adiado para as {m['at']}"),
    (rf"session will restart on a short call \((?P<at>{TIME}) tbc\)",
     lambda m: f"A sessão vai recomeçar com pouco aviso (às {m['at']}, por confirmar)"),
    (rf"estimated restart of the session at (?P<at>{TIME}) \(tbc\)",
     lambda m: f"Recomeço da sessão previsto para as {m['at']} (por confirmar)"),
    (rf"(?:race control |pit wall |team )?radio (?:check|test)(?: will be)? at (?P<at>{TIME})",
     lambda m: f"Teste de rádio às {m['at']}"),
    (rf"black and white flag - (?P<cars>{CARS}) for (?P<why>.+?)(?: at (?P<where>{PLACE}))?", lambda m: need(
        reason(m["why"]), f"Bandeira preta e branca: {cars(m['cars'])}, {{}}" + (" " + place(m["where"]) if m["where"] else ""))),
    (rf"(?P<cars>{CARS}) reported to the stewards for (?P<why>.+)", lambda m: need(
        reason(m["why"]), f"{cars(m['cars'])}: comunicado{plural(m['cars'])} aos comissários por {{}}")),
    (rf"(?P<cars>{CARS}) slow (?P<how>after|at) (?P<where>{PLACE})", lambda m:
        f"{cars(m['cars'])} lento{plural(m['cars'])} " + (place(m["where"]) if m["how"].lower() == "at" else
                                       re.sub("^n", "depois d", place(m["where"])))),
    (rf"(?P<cars>{CARS}) to the scrutineering bay", lambda m: f"{cars(m['cars'])} para as verificações técnicas"),
    (rf"(?P<cars>{CARS})(?::| -) (?P<n>\d+)[- ]seconds?(?: time)? penalty for (?P<why>.+)", lambda m: need(
        reason(m["why"]), f"{cars(m['cars'])}: penalização de {m['n']} segundos por {{}}")),
    (rf"(?P<cars>{CARS})(?::| -) drive[- ]through(?: penalty)? for (?P<why>.+)", lambda m: need(
        reason(m["why"]), f"{cars(m['cars'])}: passagem pelas boxes (drive-through) por {{}}")),
)]


def message_type(kind):
    return TYPES.get(kind.lower(), kind)


def translate(text):
    """The message in Portuguese, or None when any part of it is not understood."""
    plain = re.sub(r"\s+", " ", text).strip(" <>")
    series = re.match(r"(?i)(asian lms|alms|elms) - (.+)", plain)
    prefix = ""
    if series:
        prefix, plain = series[1].upper() + " - ", series[2]
    plain = plain.rstrip(" .")
    result = PHRASES.get(plain.lower())
    if not result:
        for pattern, build in RULES:
            match = pattern.fullmatch(plain)
            result = build(match) if match else None
            if result:
                break
    return f"{prefix}{result}." if result else None
