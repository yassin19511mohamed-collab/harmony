import type { Language } from './types'

export const LANGUAGES: { value: Language; label: string; short: string }[] = [
  { value: 'en', label: 'English', short: 'EN' },
  { value: 'ar', label: 'العربية (الفصحى)', short: 'AR' },
  { value: 'ar-EG', label: 'العربية المصرية', short: 'EG' },
  { value: 'ar-SA', label: 'العربية السعودية', short: 'SA' },
]

export function languageLabel(language: Language | string): string {
  return LANGUAGES.find((item) => item.value === language)?.label ?? 'English'
}
