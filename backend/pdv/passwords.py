"""One password policy for new accounts, resets and initial administrator."""
MESSAGE = 'Senha de 6 a 12 caracteres, com pelo menos uma maiúscula, um número e um símbolo (sem espaços).'

def validate_password(value: str) -> str:
    if not isinstance(value, str) or not 6 <= len(value) <= 12 or not all(ch.isascii() and ch.isprintable() and not ch.isspace() for ch in value) or not any(ch.isupper() for ch in value) or not any(ch.isdigit() for ch in value) or not any(not ch.isalnum() for ch in value):
        raise ValueError(MESSAGE)
    return value
