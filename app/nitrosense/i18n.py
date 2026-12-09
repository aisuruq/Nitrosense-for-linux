# SPDX-FileCopyrightText: 2026 Steban Martínez Gutiérrez (Sunshide.com)
# SPDX-License-Identifier: GPL-2.0-or-later
"""Small dependency-free translation table for the NitroSense GUI."""

from __future__ import annotations

import os
import tempfile

LANGUAGE_NAMES = {"en": "English", "es": "Español"}
current_language = "es"

_STRINGS = {
    "Fans": {"en": "Fans", "es": "Ventiladores"},
    "Lighting": {"en": "Lighting", "es": "Iluminación"},
    "Settings": {"en": "Settings", "es": "Ajustes"},
    "Operating mode": {"en": "Operating mode", "es": "Modo de funcionamiento"},
    "Operating mode changed to {mode}": {
        "en": "Operating mode changed to {mode}",
        "es": "Modo de funcionamiento cambiado a {mode}",
    },
    "Fan mode changed to {mode}": {
        "en": "Fan mode changed to {mode}",
        "es": "Modo de ventilador cambiado a {mode}",
    },
    "Same as NitroSense: adjusts the power limit and EC fan table.": {
        "en": "Same as NitroSense: adjusts the power limit and EC fan table.",
        "es": "Igual que NitroSense: ajusta el límite de potencia y la tabla de ventiladores del EC.",
    },
    "System status": {"en": "System status", "es": "Estado del sistema"},
    "System": {"en": "System", "es": "Sistema"},
    "NVIDIA GPU Core": {"en": "NVIDIA GPU Core", "es": "Núcleo de GPU NVIDIA"},
    "NVIDIA VRAM": {"en": "NVIDIA VRAM", "es": "VRAM NVIDIA"},
    "CPU fan": {"en": "CPU fan", "es": "Ventilador CPU"},
    "GPU fan": {"en": "GPU fan", "es": "Ventilador GPU"},
    "CPU usage": {"en": "CPU usage", "es": "Uso de CPU"},
    "Quiet": {"en": "Quiet", "es": "Silencio"},
    "Default": {"en": "Default", "es": "Predeterminado"},
    "Extreme": {"en": "Extreme", "es": "Extremo"},
    "Fan control": {"en": "Fan control", "es": "Control de ventiladores"},
    "Automatic": {"en": "Automatic", "es": "Automático"},
    "Maximum": {"en": "Maximum", "es": "Máximo"},
    "Custom": {"en": "Custom", "es": "Personalizado"},
    "Personalizado": {"en": "Custom", "es": "Personalizado"},
    "Fixed speed for each fan or individual automatic control.": {
        "en": "Fixed speed for each fan or individual automatic control.",
        "es": "Velocidad fija para cada ventilador o control automático individual.",
    },
    "{fan} fan automatic": {"en": "{fan} fan automatic", "es": "Ventilador {fan} automático"},
    "{fan} speed": {"en": "{fan} speed", "es": "Velocidad {fan}"},
    "Percentage": {"en": "Percentage", "es": "Porcentaje"},
    "Increases fan speed in automatic mode": {
        "en": "Increases fan speed in automatic mode",
        "es": "Aumenta la velocidad de los ventiladores en modo automático",
    },
    "Dynamic mode": {"en": "Dynamic mode", "es": "Modo dinámico"},
    "Software animations react to the system. They replace the firmware keyboard effect while active.": {
        "en": "Software animations react to the system. They replace the firmware keyboard effect while active.",
        "es": "Animaciones por software que reaccionan al equipo. Sustituyen al efecto del teclado mientras estén activas.",
    },
    "Off": {"en": "Off", "es": "Desactivado"},
    "Mode": {"en": "Mode", "es": "Modo"},
    "Speed": {"en": "Speed", "es": "Velocidad"},
    "Gradient colours": {"en": "Gradient colours", "es": "Colores del degradado"},
    "RGB keyboard": {"en": "RGB keyboard", "es": "Teclado RGB"},
    "Effect": {"en": "Effect", "es": "Efecto"},
    "Brightness": {"en": "Brightness", "es": "Brillo"},
    "Direction": {"en": "Direction", "es": "Dirección"},
    "Right to left": {"en": "Right to left", "es": "Derecha a izquierda"},
    "Left to right": {"en": "Left to right", "es": "Izquierda a derecha"},
    "Effect colour": {"en": "Effect colour", "es": "Color del efecto"},
    "Zones": {"en": "Zones", "es": "Zonas"},
    "Colour of each of the 4 zones (left to right).": {
        "en": "Colour of each of the 4 zones (left to right).",
        "es": "Color de cada una de las 4 zonas (de izquierda a derecha).",
    },
    "Zone {zone}": {"en": "Zone {zone}", "es": "Zona {zone}"},
    "Use zone 1 colour for all": {"en": "Use zone 1 colour for all", "es": "Color de la zona 1 en todas"},
    "Turn off backlight after 30 s": {
        "en": "Turn off backlight after 30 s",
        "es": "Apagar retroiluminación tras 30 s",
    },
    "Turns off when the keyboard is idle and returns when a key is pressed": {
        "en": "Turns off when the keyboard is idle and returns when a key is pressed",
        "es": "Se apaga si no se usa el teclado; vuelve al pulsar una tecla",
    },
    "Choose an animation for the keyboard.": {
        "en": "Choose an animation for the keyboard.",
        "es": "Elige una animación para el teclado.",
    },
    "Static (4 zones)": {"en": "Static (4 zones)", "es": "Estático (4 zonas)"},
    "Breathing": {"en": "Breathing", "es": "Respiración"},
    "Neon": {"en": "Neon", "es": "Neón"},
    "Wave": {"en": "Wave", "es": "Ola"},
    "Shifting": {"en": "Shifting", "es": "Desplazamiento"},
    "Keyboard and display": {"en": "Keyboard and display", "es": "Teclado y pantalla"},
    "Windows and Menu keys": {"en": "Windows and Menu keys", "es": "Teclas Windows y Menú"},
    "Disable them so they do not interrupt games": {
        "en": "Disable them so they do not interrupt games",
        "es": "Desactívalas para que no interrumpan los juegos",
    },
    "Reduces panel response time (may produce halos)": {
        "en": "Reduces panel response time (may produce halos)",
        "es": "Reduce el tiempo de respuesta del panel (puede producir halos)",
    },
    "Preferences": {"en": "Preferences", "es": "Preferencias"},
    "Temperature unit": {"en": "Temperature unit", "es": "Unidad de temperatura"},
    "Language": {"en": "Language", "es": "Idioma"},
    "Automatic restoration": {"en": "Automatic restoration", "es": "Restauración automática"},
    "Settings are saved and nitrosense-restore applies them at boot and after resume.": {
        "en": "Settings are saved and nitrosense-restore applies them at boot and after resume.",
        "es": "Los ajustes se guardan y el servicio nitrosense-restore los aplica al arrancar y al volver de suspensión.",
    },
    "Settings applied": {"en": "Settings applied", "es": "Ajustes aplicados"},
    "Reapply saved settings": {"en": "Reapply saved settings", "es": "Reaplicar ajustes guardados"},
    "About NitroSense": {"en": "About NitroSense", "es": "Acerca de NitroSense"},
    "NitroSense for Linux": {"en": "NitroSense for Linux", "es": "NitroSense para Linux"},
    "Fan, operating mode and RGB keyboard control for Acer Nitro laptops, based on reverse engineering NitroSense.\n\nIndependent project, not affiliated with Acer. NitroSense is a trademark of Acer Inc.": {
        "en": "Fan, operating mode and RGB keyboard control for Acer Nitro laptops, based on reverse engineering NitroSense.\n\nIndependent project, not affiliated with Acer. NitroSense is a trademark of Acer Inc.",
        "es": "Control de ventiladores, modos de funcionamiento y teclado RGB para portátiles Acer Nitro, a partir de la ingeniería inversa de NitroSense.\n\nProyecto independiente, sin relación con Acer. NitroSense es una marca de Acer Inc.",
    },
    "Thermal": {"en": "Thermal", "es": "Termómetro"},
    "CPU load": {"en": "CPU load", "es": "Carga de CPU"},
    "Ember": {"en": "Ember", "es": "Brasas"},
    "Left = CPU, right = GPU Core: blue to red based on temperature": {
        "en": "Left = CPU, right = GPU Core: blue to red based on temperature",
        "es": "Izquierda = CPU, derecha = núcleo de GPU: del azul al rojo según la temperatura",
    },
    "Smooth gradient between two colours": {
        "en": "Smooth gradient between two colours",
        "es": "Degradado fluido entre dos colores",
    },
    "Bar fills according to processor usage": {
        "en": "Bar fills according to processor usage",
        "es": "Barra que se llena según el uso del procesador",
    },
    "Flickering warm-toned fire effect": {
        "en": "Flickering warm-toned fire effect",
        "es": "Parpadeo de fuego en tonos cálidos",
    },
    "Monitor": {"en": "Monitor", "es": "Monitor"},
    "Ventiladores": {"en": "Fans", "es": "Ventiladores"},
    "Iluminación": {"en": "Lighting", "es": "Iluminación"},
    "Ajustes": {"en": "Settings", "es": "Ajustes"},
    "Modo de funcionamiento": {"en": "Operating mode", "es": "Modo de funcionamiento"},
    "Igual que NitroSense: ajusta el límite de potencia y la tabla de ventiladores del EC.": {
        "en": "Same as NitroSense: adjusts the power limit and EC fan table.",
        "es": "Igual que NitroSense: ajusta el límite de potencia y la tabla de ventiladores del EC.",
    },
    "Estado del sistema": {"en": "System status", "es": "Estado del sistema"},
    "Sistema": {"en": "System", "es": "Sistema"},
    "Ventilador CPU": {"en": "CPU fan", "es": "Ventilador CPU"},
    "Ventilador GPU": {"en": "GPU fan", "es": "Ventilador GPU"},
    "Uso de CPU": {"en": "CPU usage", "es": "Uso de CPU"},
    "Silencio": {"en": "Quiet", "es": "Silencio"},
    "Predeterminado": {"en": "Default", "es": "Predeterminado"},
    "Extremo": {"en": "Extreme", "es": "Extremo"},
    "Turbo": {"en": "Turbo", "es": "Turbo"},
    "Control de ventiladores": {"en": "Fan control", "es": "Control de ventiladores"},
    "Automático": {"en": "Automatic", "es": "Automático"},
    "Máximo": {"en": "Maximum", "es": "Máximo"},
    "Velocidad fija para cada ventilador o control automático individual.": {
        "en": "Fixed speed for each fan or individual automatic control.",
        "es": "Velocidad fija para cada ventilador o control automático individual.",
    },
    "Ventilador {fan} automático": {"en": "{fan} fan automatic", "es": "Ventilador {fan} automático"},
    "Velocidad {fan}": {"en": "{fan} speed", "es": "Velocidad {fan}"},
    "Porcentaje": {"en": "Percentage", "es": "Porcentaje"},
    "Aumenta la velocidad de los ventiladores en modo automático": {
        "en": "Increases fan speed in automatic mode",
        "es": "Aumenta la velocidad de los ventiladores en modo automático",
    },
    "Modo dinámico": {"en": "Dynamic mode", "es": "Modo dinámico"},
    "Animaciones por software que reaccionan al equipo. Sustituyen al efecto del teclado mientras estén activas.": {
        "en": "Software animations react to the system. They replace the firmware keyboard effect while active.",
        "es": "Animaciones por software que reaccionan al equipo. Sustituyen al efecto del teclado mientras estén activas.",
    },
    "Modo": {"en": "Mode", "es": "Modo"},
    "Desactivado": {"en": "Off", "es": "Desactivado"},
    "Velocidad": {"en": "Speed", "es": "Velocidad"},
    "Colores del degradado": {"en": "Gradient colours", "es": "Colores del degradado"},
    "Teclado RGB": {"en": "RGB keyboard", "es": "Teclado RGB"},
    "Efecto": {"en": "Effect", "es": "Efecto"},
    "Brillo": {"en": "Brightness", "es": "Brillo"},
    "Dirección": {"en": "Direction", "es": "Dirección"},
    "Derecha a izquierda": {"en": "Right to left", "es": "Derecha a izquierda"},
    "Izquierda a derecha": {"en": "Left to right", "es": "Izquierda a derecha"},
    "Color del efecto": {"en": "Effect colour", "es": "Color del efecto"},
    "Zonas": {"en": "Zones", "es": "Zonas"},
    "Color de cada una de las 4 zonas (de izquierda a derecha).": {
        "en": "Colour of each of the 4 zones (left to right).",
        "es": "Color de cada una de las 4 zonas (de izquierda a derecha).",
    },
    "Zona {zone}": {"en": "Zone {zone}", "es": "Zona {zone}"},
    "Color de la zona 1 en todas": {"en": "Use zone 1 colour for all", "es": "Color de la zona 1 en todas"},
    "Apagar retroiluminación tras 30 s": {
        "en": "Turn off backlight after 30 s",
        "es": "Apagar retroiluminación tras 30 s",
    },
    "Se apaga si no se usa el teclado; vuelve al pulsar una tecla": {
        "en": "Turns off when the keyboard is idle and returns when a key is pressed",
        "es": "Se apaga si no se usa el teclado; vuelve al pulsar una tecla",
    },
    "Elige una animación para el teclado.": {
        "en": "Choose an animation for the keyboard.",
        "es": "Elige una animación para el teclado.",
    },
    "Estático (4 zonas)": {"en": "Static (4 zones)", "es": "Estático (4 zonas)"},
    "Respiración": {"en": "Breathing", "es": "Respiración"},
    "Neón": {"en": "Neon", "es": "Neón"},
    "Ola": {"en": "Wave", "es": "Ola"},
    "Desplazamiento": {"en": "Shifting", "es": "Desplazamiento"},
    "Zoom": {"en": "Zoom", "es": "Zoom"},
    "Teclado y pantalla": {"en": "Keyboard and display", "es": "Teclado y pantalla"},
    "Teclas Windows y Menú": {"en": "Windows and Menu keys", "es": "Teclas Windows y Menú"},
    "Desactívalas para que no interrumpan los juegos": {
        "en": "Disable them so they do not interrupt games",
        "es": "Desactívalas para que no interrumpan los juegos",
    },
    "LCD Overdrive": {"en": "LCD Overdrive", "es": "LCD Overdrive"},
    "Reduce el tiempo de respuesta del panel (puede producir halos)": {
        "en": "Reduces panel response time (may produce halos)",
        "es": "Reduce el tiempo de respuesta del panel (puede producir halos)",
    },
    "Preferencias": {"en": "Preferences", "es": "Preferencias"},
    "Unidad de temperatura": {"en": "Temperature unit", "es": "Unidad de temperatura"},
    "Celsius (°C)": {"en": "Celsius (°C)", "es": "Celsius (°C)"},
    "Fahrenheit (°F)": {"en": "Fahrenheit (°F)", "es": "Fahrenheit (°F)"},
    "Idioma": {"en": "Language", "es": "Idioma"},
    "Restauración automática": {"en": "Automatic restoration", "es": "Restauración automática"},
    "Los ajustes se guardan y el servicio nitrosense-restore los aplica al arrancar y al volver de suspensión.": {
        "en": "Settings are saved and nitrosense-restore applies them at boot and after resume.",
        "es": "Los ajustes se guardan y el servicio nitrosense-restore los aplica al arrancar y al volver de suspensión.",
    },
    "No se pudo guardar la configuración": {
        "en": "Could not save configuration",
        "es": "No se pudo guardar la configuración",
    },
    "El driver nitrosense no está cargado. Ejecuta «sudo modprobe nitrosense».": {
        "en": "The nitrosense driver is not loaded. Run «sudo modprobe nitrosense».",
        "es": "El driver nitrosense no está cargado. Ejecuta «sudo modprobe nitrosense».",
    },
    "Modo solo lectura: añade tu usuario al grupo «nitrosense» y reinicia la sesión.": {
        "en": "Read-only mode: add your user to the «nitrosense» group and log in again.",
        "es": "Modo solo lectura: añade tu usuario al grupo «nitrosense» y reinicia la sesión.",
    },
    "Ajustes aplicados": {"en": "Settings applied", "es": "Ajustes aplicados"},
    "Reaplicar ajustes guardados": {"en": "Reapply saved settings", "es": "Reaplicar ajustes guardados"},
    "Acerca de NitroSense": {"en": "About NitroSense", "es": "Acerca de NitroSense"},
    "NitroSense para Linux": {"en": "NitroSense for Linux", "es": "NitroSense para Linux"},
    "Termómetro": {"en": "Thermal", "es": "Termómetro"},
    "Aurora": {"en": "Aurora", "es": "Aurora"},
    "Carga de CPU": {"en": "CPU load", "es": "Carga de CPU"},
    "Brasas": {"en": "Ember", "es": "Brasas"},
    "Izquierda = CPU, derecha = GPU: del azul al rojo según la temperatura": {
        "en": "Left = CPU, right = GPU: blue to red based on temperature",
        "es": "Izquierda = CPU, derecha = GPU: del azul al rojo según la temperatura",
    },
    "Degradado fluido entre dos colores": {
        "en": "Smooth gradient between two colours",
        "es": "Degradado fluido entre dos colores",
    },
    "Barra que se llena según el uso del procesador": {
        "en": "Bar fills according to processor usage",
        "es": "Barra que se llena según el uso del procesador",
    },
    "Parpadeo de fuego en tonos cálidos": {
        "en": "Flickering warm-toned fire effect",
        "es": "Parpadeo de fuego en tonos cálidos",
    },
}


def set_language(language: str) -> None:
    global current_language
    current_language = "en" if language == "en" else "es"


def language_path() -> str:
    config_home = os.environ.get(
        "XDG_CONFIG_HOME", os.path.join(os.path.expanduser("~"), ".config")
    )
    return os.path.join(config_home, "nitrosense", "language")


def load_language() -> str:
    try:
        with open(language_path(), encoding="utf-8") as f:
            language = f.read().strip()
    except FileNotFoundError:
        return "es"
    except UnicodeError:
        return "es"
    return language if language in LANGUAGE_NAMES else "es"


def save_language(language: str) -> None:
    if language not in LANGUAGE_NAMES:
        raise ValueError(f"unsupported language: {language}")
    path = language_path()
    directory = os.path.dirname(path)
    os.makedirs(directory, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=directory, prefix=".language-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(language + "\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def tr(text: str, **kwargs) -> str:
    entry = _STRINGS.get(text)
    translated = entry.get(current_language, text) if entry else text
    return translated.format(**kwargs) if kwargs else translated
