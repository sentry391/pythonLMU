"""List or preview offline voices without starting LMU."""
import argparse
import threading
from .neural_voice import HybridVoice as WindowsVoice


def main():
    parser = argparse.ArgumentParser(description="Prueba local de voz de PythonLMU")
    parser.add_argument("--list", action="store_true", help="Mostrar voces compatibles")
    parser.add_argument("--voice", default="")
    parser.add_argument("--rate", type=int, default=0)
    parser.add_argument("--volume", type=int, default=80)
    args = parser.parse_args()
    try:
        if args.list:
            for voice in WindowsVoice.installed_voices():
                print(f"{voice['name']} ({voice['culture']})")
        else:
            WindowsVoice(args.voice, args.rate, args.volume).speak(
                "Bienvenidos a la retransmisión de Python L M U. "
                "El piloto mejora su mejor tiempo personal en cuatro décimas.",
                threading.Event())
    except (OSError, RuntimeError, ValueError) as exc:
        parser.exit(1, f"Voz no disponible: {exc}\n")


if __name__ == "__main__":
    main()
