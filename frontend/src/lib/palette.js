// The drawing colors, in rainbow order, then neutrals.
// `value` is null for the eraser: it removes drawing instead of adding color.
export const PALETTE = [
  { id: 'red', label: 'Red', value: '#ff4d4d' },
  { id: 'orange', label: 'Orange', value: '#ff9f43' },
  { id: 'yellow', label: 'Yellow', value: '#ffd23f' },
  { id: 'lime', label: 'Lime', value: '#c8f169' },
  { id: 'green', label: 'Green', value: '#35d07f' },
  { id: 'teal', label: 'Teal', value: '#1fb5a8' },
  { id: 'cyan', label: 'Cyan', value: '#3fd5ff' },
  { id: 'blue', label: 'Blue', value: '#3d7bff' },
  { id: 'indigo', label: 'Indigo', value: '#5b4bdb' },
  { id: 'purple', label: 'Purple', value: '#b45cff' },
  { id: 'pink', label: 'Pink', value: '#ff6fb5' },
  { id: 'brown', label: 'Brown', value: '#8b5a3c' },
  { id: 'gray', label: 'Gray', value: '#8a8f88' },
  { id: 'black', label: 'Black', value: '#171a16' },
  { id: 'white', label: 'White', value: '#ffffff' },
  { id: 'eraser', label: 'Eraser', value: null },
]

// The "pick any color" swatch. Its color is chosen by the user.
export const CUSTOM_ID = 'custom'
export const DEFAULT_CUSTOM_COLOR = '#ff00aa'
