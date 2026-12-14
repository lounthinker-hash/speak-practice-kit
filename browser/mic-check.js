'use strict';
const byId = (id) => document.getElementById(id);
const statusLine = byId('status');
const preview = document.querySelector('audio');
let active, stream, localURL, limit;
function finish() {
  clearTimeout(limit);
  if (active?.state === 'recording') active.stop();
  stream?.getTracks().forEach((t) => t.stop());
  byId('stop').disabled = true;
}
byId('stop').onclick = finish;
window.addEventListener('pagehide', finish);
byId('begin').onclick = async () => {
  byId('begin').disabled = true;
  preview.pause();
  if (localURL) URL.revokeObjectURL(localURL);
  preview.removeAttribute('src');
  try {
    const media = navigator.mediaDevices;
    const candidates = (await media.enumerateDevices()).filter(
      d => d.kind === 'audioinput' && !['default','communications'].includes(d.deviceId)
        && d.label.includes('CABLE Output'));
    if (candidates.length !== 1) throw Error('无法唯一识别 CABLE Output。请检查网页麦克风权限与虚拟声卡。');
    stream = await media.getUserMedia({audio:{deviceId:{exact:candidates[0].deviceId},
      echoCancellation:false,noiseSuppression:false,autoGainControl:false}});
    if (!stream.getAudioTracks()[0]?.label.includes('CABLE Output')) throw Error('输入设备不匹配');
    const chunks = [];
    active = new MediaRecorder(stream);
    active.ondataavailable = ({data}) => { if (data.size) chunks.push(data); };
    active.onstop = () => {
      const blob = new Blob(chunks, {type:active.mimeType});
      localURL = URL.createObjectURL(blob);
      preview.src = localURL;
      statusLine.textContent = '收音已停止。请回听并检查句首和句尾。';
      byId('begin').disabled = false;
    };
    active.start();
    byId('stop').disabled = false;
    statusLine.textContent = '正在录制虚拟声卡，最多 15 秒。';
    limit = setTimeout(finish, 15000);
  } catch (e) {
    finish();
    byId('begin').disabled = false;
    statusLine.textContent = e.message;
  }
};
