"""Only forward terminal display controls. Do not let child output set/query clipboard,
programmable keys, or a title that a terminal might report back on the input side.
UTF-8 and split control strings are decoded across chunks, with bounded state.
"""
import codecs
import re

DISPLAY = re.compile(r'(?:[\d;:]*[@ABCDEFGHJKLMPSTX`abdefglmrsu]|[\d;]* q|6n|\?(?:1|7|12|25|47|1000|1002|1003|1004|1006|1015|1047|1048|1049|2004|2031)[hl]|\?2031\$p)\Z', re.ASCII)

class Display:
    def __init__(self):
        self.decode = codecs.getincrementaldecoder('utf-8')('replace')
        self.state, self.seq = 'text', ''

    def feed(self, b):
        out = []
        for c in self.decode.decode(b):
            st = self.state
            if st == 'text':
                if c == '\x1b': self.state = 'esc'
                elif c in '\r\n\t\b\a' or (ord(c) >= 32 and not 127 <= ord(c) <= 159): out.append(c)
            elif st == 'esc':
                self.seq = ''
                if c == '[': self.state = 'csi'
                elif c in ']P_^X': self.state = 'string'
                else:
                    if c in '78DEM=>': out.append('\x1b'+c)
                    self.state = 'text'
            elif st == 'csi':
                self.seq += c
                if '@' <= c <= '~':
                    if DISPLAY.fullmatch(self.seq): out.append('\x1b['+self.seq)
                    self.state = 'text'
                elif len(self.seq) > 96: self.state = 'dropcsi'
            elif st == 'dropcsi':
                if '@' <= c <= '~': self.state = 'text'
            elif st == 'string':
                if c == '\x07': self.state = 'text'
                elif c == '\x1b': self.state = 'endstring'
            elif st == 'endstring':
                self.state = 'text' if c == '\\' else 'string'
        return ''.join(out).encode('utf8')
