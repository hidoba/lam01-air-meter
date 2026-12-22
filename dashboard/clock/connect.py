"""Private, local USB configuration for the optional time module."""
import getpass,sys,time,serial
import warnings

ssid=input('Wi-Fi network name: ')
try:
    with warnings.catch_warnings():
        warnings.simplefilter('error', getpass.GetPassWarning)
        p=getpass.getpass('Wi-Fi password: ')
except getpass.GetPassWarning:
    sys.exit('Use a terminal that can hide your Wi-Fi password.')
if any(c in ssid+p for c in '\n\r\0\t') or not (1<=len(ssid.encode())<=32 and 8<=len(p.encode())<=63):
    sys.exit('Check lengths and special characters.')
mode=input('With stock radio TX isolated type ARM to enable time output, or JOIN for Wi-Fi only: ')
if mode not in ('ARM','JOIN'):
    sys.exit('Cancelled before opening the serial port.')
with serial.Serial(sys.argv[1],115200,timeout=1) as s:
    time.sleep(2)
    if mode=='JOIN':
        s.write(b'STOP\n')
    s.write(('JOIN '+ssid+'\t'+p+'\n').encode())
    del p
    if mode=='ARM':
        s.write(b'ARM\n')
    print('Monitoring clock. Use Ctrl-C to close USB.')
    try:
        while True:
            msg=s.readline().decode(errors='replace').strip()
            if msg:print(msg)
    except KeyboardInterrupt:pass
