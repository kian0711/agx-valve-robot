"""Offline inventory extracted from upstream pybind/highcontrol_pybind.cpp."""
REVISION = '95b264598ed671a76f7959a69c21b1b99f40c0b2'
SOURCE = f'https://github.com/Noetix-Robotics/noetix_sdk_bumi/blob/{REVISION}/pybind/highcontrol_pybind.cpp'
COMMANDS = 'WALK SWING SHAKE CHEER RUN START SWITCH STARTTEACH SAVETEACH ENDTEACH PLAYTEACH DANCE FALLTOSTAND STANDTOFALL DANCE1 DANCE2 TEAR DEFAULT'.split()
GUIDE = 'https://web.noetixrobotics.com/docs/'
PREVIEW = dict(CHEER='欢呼', SWING='挥手', SHAKE='握手', DANCE='舞蹈 1', DANCE1='舞蹈 2',
               DANCE2='舞蹈 3', TEAR='擦眼泪', PLAYTEACH='示教回放')
LABELS = {**PREVIEW, 'WALK':'行走', 'RUN':'预留，不可用', 'START':'切换使能状态',
          'SWITCH':'准备', 'STARTTEACH':'开始示教', 'SAVETEACH':'保存示教',
          'ENDTEACH':'结束示教（弃用）', 'FALLTOSTAND':'倒地起身',
          'STANDTOFALL':'由站立转为倒地', 'DEFAULT':'空指令（不代表停止）'}
# Work modes are not the numeric values of ControlCmd.
MODES = {0:'已使能',1:'准备',2:'行走',5:'舞蹈',8:'挥手',9:'握手',10:'欢呼',
         11:'示教中',12:'退出示教',14:'示教保存阶段一',23:'示教回放',26:'保护模式',
         27:'倒地起身',28:'由站立转为倒地',29:'示教保存阶段二',30:'未使能',
         31:'舞蹈模式 1',32:'舞蹈模式 2',33:'擦眼泪'}
MOTOR_ERRORS = {0x02:'电机过流',0x03:'电机电压过低',0x04:'编码器异常',
                0x06:'制动电压过高',0x07:'驱动器异常',0x08:'超压',0x09:'欠压',
                0x0A:'过流',0x0B:'MOS 过温',0x0C:'绕组过温',0x0D:'通信中断',0x0E:'过载'}


def catalog():
    return dict(source=SOURCE, guide=GUIDE, revision=REVISION, commands=COMMANDS,
                labels=LABELS, modes=MODES, motor_errors=MOTOR_ERRORS, preview=PREVIEW)
