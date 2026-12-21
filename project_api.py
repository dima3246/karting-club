# Модуль os читает настройки из переменных окружения Windows.
import os

# Библиотека requests отправляет HTTP-запросы к сервису погоды.
import requests

# При запуске читаем выбранный режим. Без настройки работает учебный пример.
# Для смены режима задаём API_MODE в PowerShell и перезапускаем сайт.
MODE = os.getenv("API_MODE", "demo")


# В app.py мы берём latitude и longitude из полей lat и lon выбранной трассы.
def weather(latitude, longitude):
    # Это адрес службы Open-Meteo. Для получения погоды ключ не нужен.
    url = "https://api.open-meteo.com/v1/forecast"

    # Названия параметров берём из документации Open-Meteo.
    params = {
        "latitude": latitude,         # Широта в градусах
        "longitude": longitude,       # Долгота в градусах
        "current": "temperature_2m"   # Температура сейчас на высоте 2 м
    }

    # Если запрос или разбор ответа не удастся, сработает один из блоков except.
    try:
        # Не отправляем запрос, если координаты выходят за допустимые пределы.
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            return {"error": "Проверьте координаты трассы в базе."}

        if MODE == "demo":
            # Подставляем пример в том же формате, что и ответ сервиса.
            # Интернет не нужен. В шаблоне будет пометка «Учебный пример».
            data = {"current": {"temperature_2m": 0.0}}

        elif MODE == "offline":
            # Сами вызываем ошибку ожидания, чтобы проверить сайт без сети.
            # Управление сразу перейдёт к except requests.Timeout.
            raise requests.Timeout()

        elif MODE == "live":
            # requests.get отправляет запрос GET с сервера Flask.
            # Библиотека сама добавит параметры к адресу после знака вопроса.
            # Например, для первой трассы конец адреса будет таким:
            # ?latitude=53.2786&longitude=50.2632&current=temperature_2m
            # timeout=4 ограничивает ожидание соединения и паузу между
            # порциями ответа. Если сервис молчит, страница не зависнет.
            response = requests.get(url, params=params, timeout=4)

            # Проверяем код HTTP. При ошибке, например 404 или 500,
            # метод вызовет исключение, и мы не будем разбирать ответ.
            response.raise_for_status()

            # Метод json() преобразует JSON в объекты Python.
            # Здесь ожидаем словарь. Пустой или неверный JSON вызовет ValueError.
            data = response.json()

        else:
            # Если в настройке опечатка, сообщаем, какие значения допустимы.
            return {"error": "Укажите режим API_MODE: demo, live или offline."}

        # В словаре data находим раздел current, а в нём поле temperature_2m.
        temperature = data["current"]["temperature_2m"]

        # Принимаем целые и дробные числа. Ноль тоже бывает температурой.
        # Отдельно отклоняем явно невозможные значения, в том числе бесконечность.
        if type(temperature) not in (int, float) or not -100 <= temperature <= 70:
            raise ValueError()

        # Возвращаем результат в app.py. Шаблон использует флаг demo,
        # чтобы отличить учебное значение от показаний Open-Meteo.
        return {"temperature": temperature, "demo": MODE == "demo"}

    except requests.Timeout:
        # Сюда попадаем и при настоящем тайм-ауте, и в режиме offline.
        return {"error": "Время ожидания истекло. Повторите позже."}

    except (ValueError, KeyError, TypeError):
        # JSON повреждён, нужного поля нет или вместо числа пришло другое значение.
        return {"error": "Сервис не вернул корректную температуру. Попробуйте позже."}

    except requests.RequestException:
        # При отсутствии связи или ошибке HTTP возвращаем сообщение для страницы.
        # Сведения о трассе и форма записи по-прежнему доступны.
        return {"error": "Нет связи с сервисом погоды. Попробуйте позже."}
