// 渲染图「可疑额外内容」提示的开关：localStorage 持久化（guji-ocr-extra），默认开启。
// 工具栏按钮和渲染图各读各的，所以状态只有模块级这一份，改动时通知所有订阅者。
import { useSyncExternalStore } from "react";

const STORAGE_KEY = "guji-ocr-extra";

let sessionSetting: boolean | null = null;
const listeners = new Set<() => void>();

function readSetting(): boolean {
  if (sessionSetting !== null) return sessionSetting;
  try {
    return localStorage.getItem(STORAGE_KEY) !== "off";
  } catch {
    return true;
  }
}

export function setOcrExtraHint(value: boolean) {
  sessionSetting = value;
  try {
    localStorage.setItem(STORAGE_KEY, value ? "on" : "off");
  } catch {
    /* 隐私模式等存储失败时仅本次会话生效 */
  }
  listeners.forEach((notify) => notify());
}

export const useOcrExtraHint = () =>
  useSyncExternalStore(
    (notify) => {
      listeners.add(notify);
      return () => {
        listeners.delete(notify);
      };
    },
    readSetting,
    () => true,
  );
