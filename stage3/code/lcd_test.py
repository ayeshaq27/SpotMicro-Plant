from RPLCD.i2c import CharLCD

lcd = CharLCD(i2c_expander='PCF8574', address=0x27, port=5, cols=16, rows=2)
lcd.clear()
lcd.write_string('Milo online!')
lcd.cursor_pos = (1, 0)
lcd.write_string('RDK X5 ready')
