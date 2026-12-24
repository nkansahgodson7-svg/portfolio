// Phones and tablets: skip the desktop-only GPU work (post-processing, blend layers, constant redraws). Decided once, at load.
export const LITE = window.matchMedia('(pointer: coarse)').matches || window.innerWidth <= 640
