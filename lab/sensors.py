import time, threading
import numpy as np
from .config import available, install_hint

def cameras():
    # COM wrappers own apartment-bound objects. Keep discovery off Qt's
    # shutdown path, including when a hot-plugged driver never returns.
    import sys,json,subprocess
    from pathlib import Path
    from .hardware import FLAGS
    if not available('pygrabber') or not available('cv2'):raise RuntimeError(install_hint('摄像头','pygrabber 和 OpenCV'))
    p=subprocess.run([Path(sys.executable).with_name('python.exe'),'-I','-X','utf8','-c',
        'from pygrabber.dshow_graph import FilterGraph;import json;print(json.dumps(FilterGraph().get_input_devices()))'],
        creationflags=FLAGS,capture_output=True,timeout=12)
    if p.returncode:raise RuntimeError('无法枚举 DirectShow 设备，请检查相机权限和驱动。')
    return json.loads(p.stdout.decode('utf8').splitlines()[-1])
def stream(index,stop,frame,size=(1920,1080)):
    import cv2
    cam=cv2.VideoCapture(index,cv2.CAP_DSHOW)
    try:
        if not cam.isOpened(): raise RuntimeError('摄像头不可用，请检查占用或 Windows 相机权限')
        cam.set(cv2.CAP_PROP_FRAME_WIDTH,size[0])
        cam.set(cv2.CAP_PROP_FRAME_HEIGHT,size[1])
        fails=0
        while not stop.is_set():
            ok,bgr=cam.read()
            if not ok:
                fails+=1
                if fails>12: raise RuntimeError('采集已中断，检查 USB 连接')
                time.sleep(.06)
                continue
            fails=0
            frame(bgr)
            stop.wait(.004)
    finally: cam.release()

def brightness(bgr,x,y):
    h,w=bgr.shape[:2]
    i,j=int(w*x),int(h*y)
    r=max(3,round(min(w,h)*.016))
    box=bgr[max(0,j-r):j+r,max(0,i-r):i+r]
    return int(np.percentile(np.max(box,axis=2),85))

def flash_count(values):
    if len(values)<12: raise ValueError('采样不足，请关闭预览、选择 480p 动作模式后重新开启')
    lo,hi=np.percentile(values,[10,90])
    state=None
    count=0
    for val in values:
        new=True if val>=lo+.7*(hi-lo) else False if val<=lo+.3*(hi-lo) else state
        if new!=state and state is not None: count+=1
        state=new
    if hi-lo<26: count=0
    return f'亮度范围 {min(values)}–{max(values)} / 255，检测到 {count} 次明暗切换。环境光和曝光也会影响读数'
def tone(data,sr):
    x=np.asarray(data).reshape(-1)
    y=np.abs(np.fft.rfft((x-np.mean(x))*np.hanning(len(x))))
    f=np.fft.rfftfreq(len(x),1/sr)
    m=(f>=300)&(f<=8000)
    level=20*np.log10(float(np.std(x))+1e-9)
    return f'主峰 {f[m][np.argmax(y[m])]:.0f} Hz，电平 {level:.1f} dBFS。仅代表现场声场' if level>-58 else '未检测到足够强的声音'
def microphone():
    if not available('sounddevice'):raise RuntimeError(install_hint('麦克风','sounddevice'))
    import sounddevice as sd
    rate=int(sd.query_devices(kind='input')['default_samplerate'])
    data=sd.rec(rate*2,samplerate=rate,channels=1,blocking=True,dtype='float32')
    return tone(data,rate)
def serial_sample(port,baud):
    if not available('serial'):raise RuntimeError(install_hint('串口','pyserial'))
    import serial
    from serial.tools import list_ports
    if port not in [p.device for p in list_ports.comports()]: raise ValueError('请刷新串口列表')
    with serial.Serial(port=None,baudrate=int(baud),timeout=.12) as handle:
        handle.port=port
        handle.dtr=handle.rts=False
        handle.open()
        t=time.monotonic()+4
        buf=b''
        while time.monotonic()<t and len(buf)<16000:
            buf+=handle.read(max(1,min(512,handle.in_waiting)))
    return buf.decode('utf8','replace') or '四秒内没有串口数据'
