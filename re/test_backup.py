"""Test the documented STM32 backup without opening any hardware."""
from pathlib import Path
import tempfile
from unittest.mock import patch
import stm32_read as backup

with tempfile.TemporaryDirectory() as tmp:
    folder=Path(tmp)
    data=b'AB'*(backup.SIZE//2)
    with patch.object(backup,'OUT',folder),patch('sys.argv',['stm32_read.py','--backup']), \
            patch.object(backup,'read_once',return_value=data) as read:
        for name in ('stm32f071-a.bin','stm32f071-b.bin','STM32-SHA256SUMS'):
            sentinel=folder/name
            sentinel.write_bytes(b'original')
            try:
                backup.main()
            except FileExistsError:
                pass
            else:
                raise AssertionError('existing copy accepted')
            read.assert_not_called()
            assert sentinel.read_bytes()==b'original'
            sentinel.unlink()
        backup.main()
        assert read.call_count==2
        for suffix in 'ab':
            assert (folder/f'stm32f071-{suffix}.bin').read_bytes()==data
print('Exclusive verified STM32 backup passed')
