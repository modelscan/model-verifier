import type { Locale } from '../locales'
import { zhCN } from './zh-CN'
import { en } from './en'

type WidenMessageLeaves<T> = {
  [K in keyof T]: T[K] extends string ? string : WidenMessageLeaves<T[K]>
}

export type Messages = WidenMessageLeaves<typeof zhCN>

export const messages: Record<Locale, Messages> = {
  'zh-CN': zhCN,
  en,
}
