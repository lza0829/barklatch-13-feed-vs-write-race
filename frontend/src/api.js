async function req(path, options = {}) {
  const res = await fetch(`/api${path}`, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const text = await res.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = { raw: text };
  }
  if (!res.ok) {
    const msg = data?.detail || data?.raw || res.statusText;
    throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return data;
}

export const api = {
  health: () => req("/健康"),
  boards: () => req("/板卡"),
  createBoard: (body) => req("/板卡", { method: "POST", body: JSON.stringify(body) }),
  retireBoard: (id) => req(`/板卡/${id}/撤册`, { method: "POST" }),
  feeds: (boardId) => req(boardId ? `/节拍?board_id=${boardId}` : "/节拍"),
  feed: (body) => req("/节拍/喂狗", { method: "POST", body: JSON.stringify(body) }),
  openFeed: (body) => req("/节拍/启拍", { method: "POST", body: JSON.stringify(body) }),
  settleFeed: (body) => req("/节拍/落拍", { method: "POST", body: JSON.stringify(body) }),
  openClaims: (boardId) => req(boardId ? `/节拍/未落拍?board_id=${boardId}` : "/节拍/未落拍"),
  latchEvents: (boardId) => req(boardId ? `/闩事件?board_id=${boardId}` : "/闩事件"),
  trip: (body) => req("/闩/扳闩", { method: "POST", body: JSON.stringify(body) }),
  recover: (body) => req("/闩/恢复", { method: "POST", body: JSON.stringify(body) }),
  windows: (boardId) => req(boardId ? `/复位窗?board_id=${boardId}` : "/复位窗"),
  writes: (boardId) => req(boardId ? `/写口?board_id=${boardId}` : "/写口"),
  tryWrite: (body) => req("/写口/试写", { method: "POST", body: JSON.stringify(body) }),
  miss: (boardId) => req(boardId ? `/漏喂?board_id=${boardId}` : "/漏喂"),
  closeMiss: (body) => req("/漏喂/关闭", { method: "POST", body: JSON.stringify(body) }),
  collisions: (boardId) => req(boardId ? `/碰撞桶?board_id=${boardId}` : "/碰撞桶"),
  collisionCounts: (boardId) =>
    req(boardId ? `/碰撞桶/计数?board_id=${boardId}` : "/碰撞桶/计数"),
  ledgers: (boardId) => req(boardId ? `/未落拍账?board_id=${boardId}` : "/未落拍账"),
  openLedgers: () => req("/未落拍账/开账"),
  align: () => req("/对读"),
  alignBoard: (id) => req(`/对读/板/${id}`),
  settings: () => req("/板规"),
  setSetting: (body) => req("/板规", { method: "POST", body: JSON.stringify(body) }),
  events: (boardId) => req(boardId ? `/事件?board_id=${boardId}` : "/事件"),
};
