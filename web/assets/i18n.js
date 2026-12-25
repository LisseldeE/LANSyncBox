/*
 * LANSyncBox Web UI 多语言支持
 * 语言由桌面端注入（<html data-lsb-lang="zh_CN|en_US">），与程序界面语言保持一致。
 */
(function () {
  "use strict";

  function normalizeLang(raw) {
    const s = String(raw || "").trim().toLowerCase().replace("-", "_");
    if (s === "en" || s.indexOf("en_") === 0) return "en_US";
    return "zh_CN";
  }

  const lang = normalizeLang(
    window.__LSB_LANG__ ||
    (document.documentElement && document.documentElement.dataset.lsbLang) ||
    "zh_CN"
  );
  const isEn = lang === "en_US";

  // 以中文原文为键的英文译文；新增界面文案时只需在两边同步登记
  const EN = {
    /* ---------- 顶栏 / 路径 / 操作 ---------- */
    "房间": "Room",
    "主机": "Host",
    "成员": "Member",
    "等待中": "Waiting",
    "正在连接桌面端…": "Connecting to desktop…",
    "私信": "Messages",
    "切换深浅色": "Toggle theme",
    "切换到浅色": "Switch to light theme",
    "切换到深色": "Switch to dark theme",
    "刷新": "Refresh",
    "关闭提示": "Dismiss",
    "返回上级": "Back",
    "根目录": "Root",
    "搜索": "Search",
    "搜索全部文件": "Search all files",
    "取消": "Cancel",
    "新建": "New",
    "新建文件夹": "New folder",
    "上传": "Upload",
    "上传文件": "Upload files",
    "下载": "Download",
    "移动": "Move",
    "移动到": "Move to",
    "改名": "Rename",
    "重命名": "Rename",
    "删除": "Delete",
    "名称": "Name",
    "大小": "Size",
    "修改时间": "Modified",
    "6 项": "6 items",
    "传输中 0": "Transferring 0",
    "LANSyncBox · 手机访问": "LANSyncBox · Mobile access",

    /* ---------- 传输 / 移动到 / 私信 / 弹窗 ---------- */
    "传输队列": "Transfer queue",
    "清除已完成": "Clear completed",
    "移到此处": "Move here",
    "关闭": "Close",
    "返回私信列表": "Back to conversations",
    "输入消息": "Type a message",
    "发送": "Send",
    "确定": "OK",
    "取消上传": "Cancel upload",
    "确定删除选中的 {n} 项？文件夹会连同内容一起删除，并同步到其他设备。":
      "Delete the selected {n} item(s)? Folders and their contents will be deleted and synced to other devices.",
    "加载中…": "Loading…",
    "此文件夹下没有子文件夹": "No subfolders here",
    "项目已在此文件夹": "Items are already in this folder",
    "这些项目已经在这个文件夹里": "These items are already in this folder",
    "不能把「{name}」移动到它自己内部": "Cannot move “{name}” into itself",
    "暂无其他设备，房间内其他成员上线后会出现在这里":
      "No other devices yet. Other room members will appear here when they come online.",
    "在线": "Online",
    "离线": "Offline",
    "暂无消息": "No messages yet",

    /* ---------- 校验码 / 离线 / 失效 ---------- */
    "输入校验码": "Enter access code",
    "校验码": "Access code",
    "请输入电脑端二维码下方的四位数字":
      "Enter the 4-digit code shown below the QR code on the computer.",
    "进入": "Continue",
    "请输入四位数字校验码": "Enter the 4-digit access code",
    "校验失败": "Verification failed",
    "访问链接已失效，请在桌面端重新打开「手机访问」并扫码":
      "This access link has expired. Reopen Mobile Access on the computer and scan the QR code again.",
    "访问已失效：请在桌面端「手机访问」里重新开启并扫码":
      "Access expired: reopen Mobile Access on the computer and scan the QR code again.",
    "Web UI 访问已关闭": "Web UI access is closed",
    "电脑端的「手机访问」未开启，或手机与电脑已断开连接。请在电脑端重新开启后点击重试。":
      "Mobile Access is not enabled on the computer, or the phone and computer are disconnected. Re-enable it on the computer, then tap Retry.",
    "重试": "Retry",

    /* ---------- 状态 / 提示 ---------- */
    "无法连接到电脑端": "Cannot connect to the computer",
    "请求失败（{status}）": "Request failed ({status})",
    "未连接": "Disconnected",
    "当前房间为只读，无法修改文件": "This room is read-only; files cannot be modified.",
    "房间 {room}": "Room {room}",
    "主机端": "Host",
    "成员端": "Member",
    "{n} 台设备在线": "{n} devices online",
    "等待其他设备加入": "Waiting for other devices",
    "当前目录已不可用，已重新定位到「{name}」":
      "The current folder is no longer available. Relocated to “{name}”",
    "当前目录已不可用，已重新定位到根目录":
      "The current folder is no longer available. Relocated to Root",
    "知道了": "Got it",
    "同步中": "Syncing",
    "已同步": "Synced",
    "传输中 {n}": "Transferring {n}",
    "传输完成": "Transfers complete",
    "已刷新": "Refreshed",
    "名称不能包含斜杠": "Names cannot contain slashes",
    "已新建文件夹": "Folder created",
    "已重命名": "Renamed",
    "保存": "Save",
    "创建": "Create",

    /* ---------- 列表 / 搜索 ---------- */
    "进入文件夹": "Open folder",
    "定位": "Locate",
    "等待搜索": "Waiting for search",
    "输入关键词搜索当前目录及子目录":
      "Type a keyword to search this folder and its subfolders",
    "搜索中…": "Searching…",
    "搜索中": "Searching",
    "未找到匹配项": "No matches found",
    "换个关键词试试": "Try a different keyword",
    "结果过多，仅显示前 {n} 项": "Too many results; showing the first {n}",
    "此文件夹为空": "This folder is empty",

    /* ---------- 上传 / 移动 / 删除 ---------- */
    "「{file}」已保存为「{saved}」": "“{file}” was saved as “{saved}”",
    "上传失败（{status}）": "Upload failed ({status})",
    "「{file}」{msg}": "“{file}” {msg}",
    "完成": "Done",
    "失败": "Failed",
    "中断": "Interrupted",
    "「{file}」上传中断": "“{file}” upload interrupted",
    "网络中断": "Connection lost",
    "「{file}」上传中断：网络无响应": "“{file}” upload interrupted: no response from network",
    "已取消": "Canceled",
    "超时": "Timed out",

    /* ---------- 服务端接口错误 ---------- */
    "页面资源缺失": "Page resource missing",
    "仅限局域网访问": "LAN access only",
    "尝试过于频繁，请稍后再扫码": "Too many attempts. Please scan again later.",
    "链接已失效，请重新扫码": "Link expired. Please scan the QR code again.",
    "请输入校验码": "Enter the access code",
    "尝试过于频繁，请稍后再试": "Too many attempts. Please try again later.",
    "校验码错误": "Incorrect access code",
    "会话已失效，请重新扫码": "Session expired. Please scan the QR code again.",
    "非法请求": "Invalid request",
    "当前房间为只读": "This room is read-only",
    "非法路径": "Invalid path",
    "目录不存在": "Folder not found",
    "关键词过长": "Search query is too long",
    "网页服务已关闭，上传已中断": "Web service stopped; upload interrupted",
    "同名项目是文件夹": "An item with the same name is a folder",
    "文件超过大小上限": "File exceeds the size limit",
    "文件不存在": "File not found",
    "项目不存在": "Item not found",
    "已存在同名项目": "An item with the same name already exists",
    "未选择项目": "No items selected",
    "目标文件夹不存在": "Destination folder not found",
    "不能移动到自身内部": "Cannot move a folder into itself",
    "消息为空": "Message cannot be empty",
    "消息过长": "Message is too long",
    "发送失败，对端可能已离线": "Failed to send; the peer may be offline",
    "请求格式错误": "Invalid request format",
    "对端标识无效": "Invalid peer ID",
    "文件名无效": "Invalid file name",
    "文件名包含非法字符": "File name contains invalid characters"
  };

  const ERROR_PREFIXES = {
    "读取目录失败: ": "Failed to read folder: ",
    "读取目录失败:": "Failed to read folder: ",
    "写入失败: ": "Failed to write: ",
    "写入失败:": "Failed to write: ",
    "重命名失败: ": "Failed to rename: ",
    "重命名失败:": "Failed to rename: ",
    "删除失败: ": "Failed to delete: ",
    "删除失败:": "Failed to delete: ",
    "创建失败: ": "Failed to create: ",
    "创建失败:": "Failed to create: ",
    "移动失败: ": "Failed to move: ",
    "移动失败:": "Failed to move: "
  };

  function t(key, vars) {
    if (key == null) return "";
    let text = key;
    if (isEn && Object.prototype.hasOwnProperty.call(EN, key)) text = EN[key];
    if (vars) {
      text = text.replace(/\{(\w+)\}/g, (m, k) => (
        vars[k] !== undefined && vars[k] !== null ? String(vars[k]) : m
      ));
    }
    return text;
  }

  function translateError(msg) {
    if (!isEn || !msg) return msg || "";
    const s = String(msg);
    if (Object.prototype.hasOwnProperty.call(EN, s)) return EN[s];
    for (const zh in ERROR_PREFIXES) {
      if (s.indexOf(zh) === 0) return ERROR_PREFIXES[zh] + s.slice(zh.length).trimStart();
    }
    return s;
  }

  function items(n) {
    n = Number(n) || 0;
    return isEn ? `${n} item${n === 1 ? "" : "s"}` : `${n} 项`;
  }
  function results(n) {
    n = Number(n) || 0;
    return isEn ? `${n} result${n === 1 ? "" : "s"}` : `${n} 项结果`;
  }
  function selected(n) {
    n = Number(n) || 0;
    return isEn ? `${n} selected` : `已选 ${n} 项`;
  }
  function downloadFiles(n) {
    n = Number(n) || 0;
    return isEn ? `Downloading ${n} file${n === 1 ? "" : "s"}` : `已开始下载 ${n} 个文件`;
  }
  function moveHint(n) {
    n = Number(n) || 0;
    return isEn ? `Move ${n} item${n === 1 ? "" : "s"} to this folder`
      : `将 ${n} 项移动到此文件夹`;
  }
  function moved(n) {
    n = Number(n) || 0;
    return isEn ? `Moved ${n} item${n === 1 ? "" : "s"}` : `已移动 ${n} 项`;
  }
  function deleted(n) {
    n = Number(n) || 0;
    return isEn ? `Deleted ${n} item${n === 1 ? "" : "s"}` : `已删除 ${n} 项`;
  }
  function deleteConfirm(n) {
    n = Number(n) || 0;
    return isEn
      ? t("确定删除选中的 {n} 项？文件夹会连同内容一起删除，并同步到其他设备。", { n })
      : `确定删除选中的 ${n} 项？文件夹会连同内容一起删除，并同步到其他设备。`;
  }

  // 静态骨架文案按原文精确匹配翻译（在动态脚本执行前调用一次）
  function apply(root) {
    if (!isEn) return;
    root = root || document.body || document.documentElement;
    if (!root) return;
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
      acceptNode(node) {
        const raw = node.nodeValue;
        if (!raw || !raw.trim()) return NodeFilter.FILTER_REJECT;
        const parent = node.parentElement;
        if (!parent || /^(SCRIPT|STYLE|TEXTAREA)$/.test(parent.tagName)) {
          return NodeFilter.FILTER_REJECT;
        }
        return NodeFilter.FILTER_ACCEPT;
      }
    });
    const nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    for (const node of nodes) {
      const raw = node.nodeValue;
      const key = raw.trim();
      if (!Object.prototype.hasOwnProperty.call(EN, key)) continue;
      const start = raw.indexOf(key);
      node.nodeValue = raw.slice(0, start) + EN[key] + raw.slice(start + key.length);
    }
    if (root.querySelectorAll) {
      root.querySelectorAll("[title], [aria-label], [placeholder]").forEach((el) => {
        ["title", "aria-label", "placeholder"].forEach((attr) => {
          const val = el.getAttribute(attr);
          if (val && Object.prototype.hasOwnProperty.call(EN, val)) {
            el.setAttribute(attr, EN[val]);
          }
        });
      });
    }
  }

  document.documentElement.lang = isEn ? "en" : "zh-CN";

  window.LSB_I18N = {
    lang,
    isEn,
    t,
    error: translateError,
    apply,
    items,
    results,
    selected,
    downloadFiles,
    moveHint,
    moved,
    deleted,
    deleteConfirm
  };
})();
