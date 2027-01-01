# Qwen3-ASR 个人听写（Linux X11）

已在 Voxtype 0.7.5 和 2.0.0、GNOME X11、GTX 1660 Ti 6 GB 上验证核心功能。此安装入口独立于旧版 Whisper 方案，请勿同时开启旧鼠标监听器。

按住鼠标前进键（X11 按钮 9）说话，松开提交。F8 切换录音，Esc 在录音或识别中取消。面板读取 Voxtype 的状态文件和 16 字节音量帧，在指针所在屏幕显示时长、音量和识别状态。完成标记表示粘贴脚本已返回成功，不能确认目标应用已接收文字。请为这些快捷键留出空间。

## 技术词纠正

在 `[text].replacements` 中按整词纠正 Git Hub → GitHub、VoxTyp / Vox Type → Voxtype、Qwen 3 → Qwen3、Json → JSON，保留原有中文标点规则。默认关闭模糊词库和口语清理，避免误改 JSON5、域名或删除技术指令中的否定词。已有安装只需合并这五项，无需重装模型。

## 准备

需要用户级 systemd、X11、PulseAudio 或 PipeWire 兼容层、paplay、xdotool、xprop、OpenCC、curl、系统 Python 3.11+ 和 GTK3 PyGObject。先安装支持 remote、Whisper VAD 和 record cancel 的 voxtype 到 ~/.local/bin/voxtype。执行 `voxtype setup vad` 后确认 ~/.local/share/voxtype/models/ggml-silero-vad.bin 可读。配置使用本地剪贴板自动粘贴，建议只在可信桌面使用。

以下命令从仓库根目录执行。为避免影响其他 ASR 服务，使用专用虚拟环境。先按 [PyTorch 安装指南](https://pytorch.org/get-started/locally/) 选用适配驱动的 CUDA 版本，确认支持 sm_75。原机使用 torch 2.15.0+cu132、Triton 3.9.0 和 Python 3.11。依赖未全量锁定。

```bash
d="$HOME/.local/share/voxtype/qwen17"
python3.11 -m venv "$d/venv"
source "$d/venv/bin/activate"
# 在这里安装与本机匹配的 CUDA 版 torch 及 Triton
python -m pip install -r personal/qwen/requirements.txt
hf download Qwen/Qwen3-ASR-1.7B --local-dir "$d/model"
PYTHONPATH=personal/qwen/asr python personal/qwen/tests/check_int8.py
python personal/qwen/setup.py install
```

安装会替换当前用户的 Voxtype 配置、相关脚本和三个用户服务，将旧文件与服务状态保存在 ~/.local/share/voxtype/qwen-profile-backup。安装前请结束听写。已有自定义 systemd drop-in 会继续生效。安装器只接受普通目标文件，已有备份时拒绝重复安装。模型、录音和缓存不在仓库中。

## 验证

```bash
curl -fsS http://127.0.0.1:18763/health
systemctl --user is-active voxtype voxtype-controls qwen-voxtype
bash personal/qwen/tests/bench.sh /path/to/mono-16k.wav
bash personal/qwen/tests/install.sh
bash personal/qwen/tests/control.sh  # 需要 xvfb-run 与 xauth
```

基准脚本只向本机接口发送指定的 16 kHz 单声道 PCM16 WAV。第 0 次预热，后五次报告 HTTP 秒数。安装测试使用临时 HOME，不启动服务。

服务只监听回环地址，未设置鉴权。同机其他用户也可调用。344 个线性层采用 INT8，词嵌入留在 CPU。自定义 Triton DP4A 实现依赖 bitsandbytes 内部接口，升级前请重新运行算子测试。只在贪心生成时使用末位置输出优化。启动显存不足或 GPU 推理异常时切换到 CPU，释放显存后执行 `systemctl --user restart qwen-voxtype` 重试。录音上限 60 秒，长音频和其他程序同时推理可能增加显存压力。

## 恢复或卸载

执行 `python3 personal/qwen/setup.py restore` 或 `python3 personal/qwen/setup.py uninstall`，还原安装前的文件和服务状态。检测到文件被手动改动时会停止，请先自行保留改动。模型、虚拟环境和运行缓存由用户独立管理。��原只适用于本安装器创建的备份。
