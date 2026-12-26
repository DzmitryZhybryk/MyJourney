from app.shared.exceptions.base import InvariantViolationError


class KafkaTopicCreationError(InvariantViolationError):
    """Брокер отказался создать топик: ему не подходит имя, число партиций или настройки из объявления."""

    message = "Kafka не создала топик"


class KafkaTopicConfigurationError(InvariantViolationError):
    """Брокер отказался применить к существующему топику настройки из объявления."""

    message = "Kafka не применила настройки топика"


class KafkaPollingStoppedError(InvariantViolationError):
    """
    Читатель давно не получает от брокера никаких ответов, даже пустых.

    Либо брокер недоступен, либо в клиенте умерла фоновая задача чтения: сам клиент о ней не сообщает.
    """

    message = "Kafka давно не отвечает читателю"
