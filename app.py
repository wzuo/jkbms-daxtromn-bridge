import time
import sys
import os
import io
import struct
import serial
from collections import namedtuple

SLEEP_TIME = 10
JK_BMS_DEVICE = '/dev/ttyUSB0'
INVERTER_DEVICE = '/dev/ttyUSB1'

BatteryData = namedtuple('BatteryData', ['cell_voltages', 'cell_delta_voltage', 'voltage', 'temp_mosfet', 'temp_1', 'temp_2', 'current', 'capacity'])
CellVoltage = namedtuple('CellVoltage', ['voltage'])

try:
    bms = serial.Serial(JK_BMS_DEVICE)
    bms.baudrate = 115200
    bms.timeout  = 0.2
except:
    print("JK-BMS not found.")
    sys.exit(1)

try:
    inverter = serial.Serial(INVERTER_DEVICE)
    inverter.baudrate = 115200
    inverter.timeout  = 0.2
except:
    print("Inverter not found.")
    sys.exit(2)


def send_bms_command(bms_device, cmd_string):
    cmd_bytes = bytearray.fromhex(cmd_string)
    for cmd_byte in cmd_bytes:
        hex_byte = ("{0:02x}".format(cmd_byte))
        bms_device.write(bytearray.fromhex(hex_byte))


def read_bms(bms_device, ident) -> BatteryData:
    cell_voltages = []
    # cell voltages
    send_bms_command(bms_device, '4E 57 00 13 00 00 00 00 06 03 00 00 00 00 00 00 68 00 00 01 29')
    
    time.sleep(.1)
    if bms_device.inWaiting() >= 4 :
        if bms_device.read(1).hex() == '4e' : # header byte 1
            if bms_device.read(1).hex() == '57' : # header byte 2
                # next two bytes is the length of the data package, including the two length bytes
                length = int.from_bytes(bms_device.read(2), byteorder='big')
                length -= 2 # Remaining after length bytes

                # Lets wait until all the data that should be there, really is present.
                # If not, something went wrong. Flush and exit
                available = bms_device.inWaiting()
                if available != length :
                    time.sleep(0.1)
                    available = bms_device.inWaiting()
                    #if it's not here by now, exit
                    if available != length :
                        bms_device.reset_input_buffer()
                        raise Exception("Something went wrong reading the data...")

                # Reconstruct the header and length field
                b = bytearray.fromhex("4e57")
                b += (length+2).to_bytes(2, byteorder='big')

                # Read all the data
                data = bytearray(bms_device.read(available))
                # And re-attach the header (needed for CRC calculation)
                data = b + data

                # Calculate the CRC sum
                crc_calc = sum(data[0:-4])
                # Extract the CRC value from the data
                crc_lo = struct.unpack_from('>H', data[-2:])[0]

                # Exit if CRC doesn't match
                if crc_calc != crc_lo :
                    bms_device.reset_input_buffer()
                    raise Exception("CRC Wrong")

                # The actual data we need
                data = data[11:length-19] # at location 0 we have 0x79

                # The byte at location 1 is the length count for the cell data bytes
                # Each cell has 3 bytes representing the voltage per cell in mV
                bytecount = data[1]

                # We can use this number to determine the total amount of cells we have
                cellcount = int(bytecount/3)

                # Voltages start at index 2, in groups of 3
                for i in range(cellcount) :
                    voltage = struct.unpack_from('>xH', data, i * 3 + 2)[0]/1000
                    cell_voltage = CellVoltage(voltage=voltage)
                    cell_voltages.append(cell_voltage)
                
                voltage_delta = max(voltages) - min(voltages)
                
                # Temperatures are in the next nine bytes (MOSFET, Probe 1 and Probe 2), register id + two bytes each for data
                # Anything over 100 is negative, so 110 == -10                    
                temp_mosfet = struct.unpack_from('>H', data, bytecount + 3)[0]
                if temp_mosfet > 100 :
                    temp_mosfet = -(temp_mosfet - 100)
                temp_1 = struct.unpack_from('>H', data, bytecount + 6)[0]   
                if temp_1 > 100 :
                    temp_1 = -(temp_1 - 100)
                temp_2 = struct.unpack_from('>H', data, bytecount + 9)[0]
                if temp_2 > 100 :
                    temp_2 = -(temp_2 - 100)
                    
                # Battery voltage
                voltage = struct.unpack_from('>H', data, bytecount + 12)[0]/100

                # Current
                # There are two different versions of the protocol that encode the current differently.
                # We distinguish by the lenngth of the data sent. This is likely not going to be correct on non-16s packs. 
                value = struct.unpack_from('>H', data, bytecount + 15)[0]
                current = 0
                if length < 260:
                    current = (10000 - value)*0.01
                else:
                    if (value & 0x8000) == 0x8000 :
                        current = (value & 0x7FFF)/100
                    else :
                        current = ((value & 0x7FFF)/100) * -1
                    
                # Remaining capacity, %
                capacity = struct.unpack_from('>B', data, bytecount + 18)[0]   

        bms_device.reset_input_buffer()
        return BatteryData(cell_voltages=cell_voltages, cell_delta_voltage=voltage_delta, voltage=voltage, temp_mosfet=temp_mosfet, temp_1=temp_1, temp_2=temp_2, current=current, capacity=capacity)


def send_inverter(inverter_device, battery_data: BatteryData):
    # gpt crap
    info = b''
    info += struct.pack('>H', int(battery_data.voltage * 10))
    info += struct.pack('>h', int(battery_data.current * 10))
    info += struct.pack('B', int(battery_data.capacity))
    info += struct.pack('B', 0x00)  # alarms placeholder
    info += struct.pack('B', len(battery_data.cell_voltages))
    for cv in battery_data.cell_voltages:
        info += struct.pack('>H', int(cv.voltage * 1000))

    ver = b'\x32'
    adr = b'\x00'
    cid1 = b'\xDD'
    cid2 = b'\xA5'
    length = struct.pack('>H', len(info))
    body = ver + adr + cid1 + cid2 + length + info
    checksum = (0xFF - (sum(body) & 0xFF)) + 1
    frame = b'\x7E' + body + struct.pack('B', checksum & 0xFF) + b'\x0D'
    # end
    inverter_device.write(frame)


while True:
    # read data from BMS
    battery_data = read_bms(bms, "1")
    print(battery_data)

    # send data to inverter
    send_inverter(inverter, battery_data)

    time.sleep(SLEEP_TIME)
