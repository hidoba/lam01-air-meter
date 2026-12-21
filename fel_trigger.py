"""Send only the LAM01 BT1 ASCII recovery request to a named TTL adapter."""
import argparse
import time


def send(port):
    # The bootloader polls once. Bound both rate and duration.
    for _ in range(200):
        if port.write(b'2') != 1:
            raise RuntimeError('Short serial write')
        time.sleep(0.01)
    port.flush()


if __name__ == '__main__':
    import serial
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('port', help='Adapter TX to verified Allwinner PA3 RX via powered isolation')
    args = parser.parse_args()
    with serial.Serial(args.port, 115200, exclusive=True, write_timeout=0.25) as port:
        print('Sending ASCII 2 for about two seconds', flush=True)
        send(port)
    print('Done. Check USB enumeration with python3 lam01_update.py probe')
