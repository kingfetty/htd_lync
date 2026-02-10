from lync_serial_controller import LyncSerialController


def main() -> None:
    controller = LyncSerialController(logger=print)

    controller.on_zone_updated.append(
        lambda status: print(f"Zone {status.zone} status: {status}")
    )
    controller.on_zone_exists.append(lambda report: print(f"Zones: {report.zones}"))
    controller.on_zone_name.append(
        lambda name: print(f"Zone {name.zone_address} name: {name.name}")
    )
    controller.on_source_name.append(
        lambda source: print(f"Source {source.channel} name: {source.name}")
    )
    controller.on_echo_data.append(lambda text: print(f"Echo: {text}"))

    controller.start("192.168.1.25", 10006)
    controller.query_id()
    controller.get_all_zone_status()

    input("Press Enter to stop...\n")
    controller.stop()


if __name__ == "__main__":
    main()
