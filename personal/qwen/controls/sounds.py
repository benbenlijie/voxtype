import math
import struct
import wave

for name, f, g in [("start", 580, 930), ("stop", 860, 490), ("error", 300, 180)]:
    with wave.open(name + ".wav", "wb") as w:
        w.setparams((1, 2, 24000, 0, "NONE", ""))
        w.writeframes(
            b"".join(
                struct.pack(
                    "<h",
                    int(
                        3300
                        * math.sin(math.pi * i / 2880) ** 2
                        * math.sin(2 * math.pi * (f + (g - f) * i / 5760) * i / 24000)
                    ),
                )
                for i in range(2880)
            )
        )
