"""Private, local USB configuration for the optional time module."""
import getpass,sys,time,serial
with serial.Serial(sys.argv[1],115200,timeout=1) as s:
    time.sleep(2)
    ssid=input('Wi-Fi network name: ')
    p=getpass.getpass('Wi-Fi password: ')
    if any(c in ssid+p for c in '\n\r\0\t') or not (1<=len(ssid.encode())<=32 and 8<=len(p.encode())<=63):
        sys.exit('Check lengths and special characters.')
    s.write(('JOIN '+ssid+'\t'+p+'\n').encode())
    del p
    if input('Confirm the stock radio TX is physically isolated. Type ARM to enable time output: ')=='ARM':
        s.write(b'ARM\n')
    print('Monitoring clock. Use Ctrl-C to close USB.')
    try:
        while True:
            msg=s.readline().decode(errors='replace').strip()
            if msg:print(msg)
    except KeyboardInterrupt:pass
