"""Index the backed-up factory images. Static addresses, no hardware operations."""
import csv, json, os, re, struct
from pathlib import Path
from extract import ROOT, OUT
from disasm import dis,paths

# Human-confirmed landmarks. Addresses are offsets in each decompressed section.
names={
's':{
0x184:'screen_rx',0x5e6:'screen_activity_case',0x8e8:'screen_tx',0x8f0:'screen_reply_task',
0x92e:'status_81_case',0x13be:'hcho_rx',0x14c0:'schedule_hcho',0x16bc:'systick_config',
0x16e6:'boot_init',0x18ac:'power_down',0x1ac4:'power_up',0x1ce8:'radio_restart_task',
0x1d56:'start_grace_period',0x1ddc:'slow_tick_divider',0x1e40:'mode_countdown',
0x1ea8:'mode_transition',0x1fd4:'apply_mode_to_sensor_gpio',0x2128:'power_inputs',
0x22d0:'uart1_init',0x2396:'ble_send',0x23b0:'uart2_mux',0x250a:'sensor_send',
0x2524:'uart3_init',0x25f4:'uart3_send',0x260e:'uart4_init',0x26ec:'uart4_send',
0x27c2:'co2_pwm_tick',0x2b56:'pm_timeout',0x2ba2:'pm25_adjust',0x2c32:'pms_rx',
0x2f96:'rtc_set_time',0x3030:'rtc_get_time',0x307c:'rtc_set_date',0x312c:'rtc_get_date',
0x318c:'bin_to_bcd',0x31a2:'bcd_to_bin',0x3236:'ble_rx',0x34a8:'ble_tx_wrapper',0x372c:'ble_task',
0x3a00:'save_co2_zero',0x3a32:'save_gas_zero',0x3a64:'save_settings',
0x3a9c:'clear_history_ram',0x3ae8:'append_hour',0x3b66:'store_history_flash',
0x3b76:'reset_history_flash',0x4036:'rtc_snapshot',0x4060:'clock_task',0x4156:'watchdog_feed',
0x4758:'radio_rx',0x4c72:'radio_status_case',0x4cd8:'radio_clock_case',0x4d24:'radio_send',
0x529c:'radio_task',0x53f4:'commit_radio_time_case',0x5744:'tim3_config',
0x57f0:'service_tick',0x5950:'sample_button',0x5b0e:'handle_button',
0x5c76:'adc_read',0x5d0c:'write_page_words',0x619c:'SysTick',0x61de:'TIM3',
0x6206:'USART1',0x624e:'USART2',0x62aa:'USART3_4',0x652c:'Reset',0x6602:'main'},
'a':{
0x59c4:'allocate',0x59f4:'release',0xb9d0:'open_uart2',0xba7c:'uart_read',0xbab0:'uart_write',
0xbae0:'encode_command',0xbe84:'send_command',0xbf64:'check_envelope',0xc270:'handle_reply',
0xc7a0:'copy_cached_status',0xc81c:'uart_thread',0xc8bc:'uart_start',0xc9c4:'uart_cleanup',
0xd464:'paint_digits',0xd554:'digits_proc',0xd730:'create_digits',0xd958:'get_layout',
0xda88:'create_surface',0xdd30:'main_create',0xdf38:'parent_proc',0xeb50:'arm_timer_19',
0xebbc:'stop_timer_19',0x121b8:'power_notification',0x19ec0:'pairing_path',
0x1f640:'paint_dashboard',0x1f79c:'touch_handler',0x1fae8:'scene_proc',0x208b4:'create_scene'},
'o':{0x219c:'create_timer',0xdE50:'default_proc',0xf3c0:'select_layer',0x1d854:'draw_bmp'}}
def save_csv(file,header,rows):
    with (OUT/file).open('w',newline='') as f:
        w=csv.writer(f)
        w.writerow(header)
        w.writerows(rows)

def main():
    os.umask(0o077)
    idx=json.loads((OUT/'layout.json').read_text())
    out=OUT/'asm'
    out.mkdir(exist_ok=True)
    b=(ROOT/'lam01-backup/stm32f071-a.bin').read_bytes()
    vt=struct.unpack_from('<48I',b)
    save_csv('vectors.csv',('vector','address','offset','role'),
             [(i,hex(v),hex((v&~1)-0x8000000) if v and i else '',
               'initial_sp' if not i else names['s'].get((v&~1)-0x8000000,''))for i,v in enumerate(vt)])
    save_csv('labels.csv',('listing','offset','label'),
             [(f'{key}.asm',hex(off),role) for key,d in names.items() for off,role in sorted(d.items())])
    pages=struct.unpack_from('<6I',b,0x1f000)
    assert pages==(0,0,1,2,2,1)
    records=[struct.unpack_from('<H6B3H2BI',b,0x1f800+n*20) for n in range(25)]
    save_csv('hourly.csv',('slot','year','month','day','hour','minute','flag6','flag7','pm','gas','co2','valid_or_count','flag15','word16'),
             [(i,*t) for i,t in enumerate(records)])
    print('Saved settings',pages,'history records marked valid',sum(r[-3]==1 for r in records[:24]))
    # Include every first section, even resource-heavy modules. Do not equate
    # a linear sweep with reachable code or assume every data word is executable.
    images=[('s',paths['s'],0x08000000)]
    for e in idx:
        if 'sections' in e:
            d=e['sections'][0]
            target=OUT/Path(e['path']).parent/d['file']
            images.append((e['path'],target,d['address']))
    for f in ('epos.img','standby.bin'):
        images.append((f,OUT/'root'/f,None))
    spi=(ROOT/'lam01-backup/gd25q64c-a.bin').read_bytes()
    for pos in (0,0x6000):
        part=spi[pos:pos+struct.unpack_from('<I',spi,pos+16)[0]]
        dest=OUT/part[4:12].decode('ascii')
        dest.write_bytes(part)
        images.append((dest.name,dest,None))
    summary=[]
    calls=[]
    for name,p,base in images:
        key=next((k for k,f in paths.items() if f.resolve()==p.resolve()),None)
        listing=OUT/(key+'.asm') if key else out/(name.replace('/','_')+'.asm')
        if not key:
            paths['extra']=p
            listing.write_text('\n'.join(dis('extra'))+'\n')
        rel=str(listing.relative_to(OUT))
        summary.append((str(p.absolute().relative_to(ROOT)),hex(base) if base is not None else '',p.stat().st_size,rel))
        for line in listing.read_text().splitlines():
            match=re.fullmatch(r'([a-f0-9]+) bl ([a-f0-9]+)',line)
            if match:
                target=int(match[2],16)
                if target<p.stat().st_size:
                    calls.append((rel,match[1],match[2],names.get(key,{}).get(target,'')))
    save_csv('modules.csv',('path','load_base','file_length','listing'),summary)
    save_csv('calls.csv',('listing','site_hex','target_hex','label'),calls)
    print(len(summary),'listings,',len(calls),'candidate direct call sites,',sum(map(len,names.values())),'named landmarks')
if __name__=='__main__':main()
