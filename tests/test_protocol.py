import unittest,struct,math
from modbus_explorer.protocol import *
class ProtocolTests(unittest.TestCase):
    def test_crc_and_rtu_known_vector(self):
        self.assertEqual(rtu_frame(1,read_pdu(3,0,10)).hex(),'01030000000ac5cd')
        self.assertEqual(crc16(bytes.fromhex('01030000000A')),0xCDC5)
    def test_address_conventions_are_explicit(self):
        self.assertEqual(address('40001','0-basiert',3),40001)
        self.assertEqual(address('40001','Referenz',3),0)
        self.assertEqual(address('400001','Referenz',3),0)
        self.assertEqual(address('1','1-basiert',3),0)
        self.assertEqual(address('0x10'),16)
        self.assertEqual(reference(65535,3),'465536')
        for value,notation in [('0','1-basiert'),('65536','0-basiert'),('30001','Referenz')]:
            with self.assertRaises(ValueError):address(value,notation,3)
    def test_counts_and_wire_limits(self):
        for fc,start,count in [(3,0,126),(4,65535,2),(1,0,2001),(3,-1,1),(3,0,0)]:
            with self.assertRaises(ValueError):read_pdu(fc,start,count)
        with self.assertRaises(ValueError):write_pdu(16,0,list(range(124)))
        with self.assertRaises(ValueError):write_pdu(6,0,[1,2])
        with self.assertRaises(ValueError):rtu_frame(0,b'\x03\0\0\0\1')
    def test_response_bytecount_and_exception_presence(self):
        req=read_pdu(3,1,2);r=parse_response(1,req,bytes.fromhex('03040000ffff'));self.assertEqual(r.values,(0,65535))
        for p in [bytes.fromhex('03020001'),bytes.fromhex('040400000001'),b'']:
            with self.assertRaises(ProtocolError):parse_response(1,req,p)
        self.assertTrue(parse_response(7,req,bytes([131,2])).presence)
        self.assertFalse(parse_response(9,req,bytes([131,11])).presence)
    def test_writes_ack_and_bit_order(self):
        self.assertEqual(write_pdu(5,9,[True]).hex(),'050009ff00')
        request=write_pdu(15,0,[1,0,1,0,0,0,0,1,1]);self.assertEqual(request.hex(),'0f00000009028501')
        self.assertEqual(parse_response(1,read_pdu(1,0,9),bytes.fromhex('01028501')).values,(True,False,True,False,False,False,False,True,True))
        req=write_pdu(16,10,[1,2]);self.assertIsNone(parse_response(1,req,req[:5]).exception)
        with self.assertRaises(ProtocolError):parse_response(1,req,bytes.fromhex('10000b0002'))
    def test_data_types_and_byte_word_orders(self):
        for kind,value in [('UInt16',65535),('Int16',-5),('UInt32',4000000000),('Int32',-123456),('UInt64',2**63+7),('Int64',-2**50),('Float32',12.5),('Float64',123456.125)]:
            for byte in ['Big Endian','Little Endian']:
                for word in ['Normal','Umgekehrt']:
                    with self.subTest(kind=kind,byte=byte,word=word):self.assertEqual(decode(encode(value,kind,byte,word),kind,byte,word),value)
        self.assertEqual(encode('12,5','Float32'),[0x4148,0])
        for value,kind in [('NaN','Float32'),('inf','Float64'),('65536','UInt16'),('-1','UInt16')]:
            with self.assertRaises(ValueError):encode(value,kind)
