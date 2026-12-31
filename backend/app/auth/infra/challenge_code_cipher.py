from functools import cache

from app.shared.infra.crypto.fernet import FernetSecretCipher
from app.shared.settings import settings


@cache
def get_challenge_code_cipher() -> FernetSecretCipher:
    """
    Возвращает singleton ``FernetSecretCipher`` с ключом одноразовых кодов из настроек.

    Scenarios:
        - отправка и ввод кода в диалоге «Подтвердите email»
        - фоновая отправка письма с кодом
    """
    return FernetSecretCipher(settings.CHALLENGE_CODE_ENCRYPTION_KEY)
