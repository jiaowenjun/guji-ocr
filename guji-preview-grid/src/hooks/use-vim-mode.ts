// 编辑器 vim 模式开关：localStorage 持久化（guji-vim），默认关闭。
// 开启后 GujiEditor 挂载 @replit/codemirror-vim（normal/insert 双模态，
// normal 为初始模态，i/a/A/o/O/c/C 等进入 insert，Esc 返回）。
import { useCallback, useState } from "react";

const STORAGE_KEY = "guji-vim";

// 本次会话内切换过的值。开关由 DatasetWorkspace 持有，三栏会随页清单重读卸载重挂；
// 存储不可写（隐私模式等）时设置只在内存里，重挂载不能把它弹回默认。
let sessionSetting: boolean | null = null;

function readSetting(): boolean {
  if (sessionSetting !== null) return sessionSetting;
  try {
    return localStorage.getItem(STORAGE_KEY) === "on";
  } catch {
    return false;
  }
}

export function useVimMode() {
  const [enabled, setEnabled] = useState(readSetting);

  const update = useCallback((v: boolean) => {
    sessionSetting = v;
    try {
      localStorage.setItem(STORAGE_KEY, v ? "on" : "off");
    } catch {
      /* 隐私模式等存储失败时仅内存生效 */
    }
    setEnabled(v);
  }, []);

  return { enabled, update };
}
