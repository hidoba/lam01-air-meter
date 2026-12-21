"""Check the STM32 side of a possible Wi-Fi relay. No radio or hardware I/O."""
from extract import ROOT, verified
from protocol import radio
from replay import CPU, R

verified('stm32f071', '5a456f5d59338604e7fa0430900054d1219e81e4b69a503b6ec5b4afcf959380')
for image, unknown in [('lam01-backup/stm32f071-a.bin', 1),
                       ('dashboard/build/TEST-stm32f071.bin', 0)]:
    path = ROOT / image
    baseline = CPU(path).poll()
    m = CPU(path)
    # Inject at the STM32 UART4 receive register. No assumption about which
    # packets the fitted Wi-Fi module will accept or produce on a real link.
    m.rx(0x4758, radio(0x7001, b'LAM01-RELAY-TEST'))
    assert m.u.mem_read(R + 0x675, 1)[0] == unknown
    m.call(0x529c)
    assert m.tx == []
    assert m.poll() == baseline
    # A supported "connected" notification should generate a clock request.
    control = CPU(path)
    control.rx(0x4758, radio(1004, bytes([3, 0, 0, 0])))
    control.call(0x529c)
    assert control.tx == [radio(1005, b'')], control.tx
    print(path.name, 'unknown count', unknown, 'no marker forwarded, clock control passed')
