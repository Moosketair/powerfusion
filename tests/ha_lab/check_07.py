"""Real MQTT, Recorder and Core on a disposable config, including rollback."""
import check_04
import check_06


def scenario(lab):
    check_06.scenario(lab, previous="0.1.0-alpha.4", target="0.1.0-alpha.5")


if __name__ == "__main__":
    check_04.VERSION = "0.1.0-alpha.5"
    check_06.main(scenario)
