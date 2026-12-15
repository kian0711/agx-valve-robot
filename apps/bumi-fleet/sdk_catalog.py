"""Offline inventory extracted from upstream pybind/highcontrol_pybind.cpp."""
REVISION = '95b264598ed671a76f7959a69c21b1b99f40c0b2'
SOURCE = f'https://github.com/Noetix-Robotics/noetix_sdk_bumi/blob/{REVISION}/pybind/highcontrol_pybind.cpp'
COMMANDS = 'WALK SWING SHAKE CHEER RUN START SWITCH STARTTEACH SAVETEACH ENDTEACH PLAYTEACH DANCE FALLTOSTAND STANDTOFALL DANCE1 DANCE2 TEAR DEFAULT'.split()
PREVIEW = dict(CHEER='欢呼', SWING='摆动', SHAKE='摇摆', DANCE='舞蹈', DANCE1='舞蹈 1', DANCE2='舞蹈 2', PLAYTEACH='示教回放')


def catalog():
    return dict(source=SOURCE, revision=REVISION, commands=COMMANDS, preview=PREVIEW)
