// Any code from the shared catalogue in lib/languages.ts.
export type Language = string

export interface Profile {
  id: number
  couple_id: number
  display_name: string
  language: Language
  avatar_color: string
  pin_enabled: boolean
  last_active_at: string | null
}

export interface AccountInfo {
  id: number
  email: string
  display_name: string
}

export interface AccountStatus {
  account: AccountInfo | null
  profile: Profile
  couple: Couple
  profiles: Profile[]
  partner_joined: boolean
  seats_left: number
}

export interface SessionPayload {
  token: string
  profile: Profile
  account: AccountInfo
  couple: Couple
  profiles: Profile[]
  partner_joined: boolean
  seats_left: number
}

export interface InvitePreview {
  couple_name: string
  invited_by: string | null
  expires_at: string
  seats_left: number
}

export interface Couple {
  id: number
  name: string
}

export interface Space extends Couple {
  profiles: Profile[]
}

export interface Room {
  id: number
  couple_id: number
  title: string
  description: string
  icon: string
  archived: boolean
  created_at: string
  updated_at: string
  session_count?: number
  last_session_at?: string | null
  last_report_at?: string | null
  progress_indicator?: ProgressIndicator | null
}

export type ProgressIndicator = 'improving' | 'unchanged' | 'needs_attention'

export interface Topic {
  key: string
  label: string
  label_ar?: string
}

export interface TopicGroup {
  key: string
  title: string
  title_ar: string
  topics: Topic[]
}

export interface OnboardingAnswer {
  topic_key: string
  topic_group: string
  label: string
  label_ar?: string | null
  note: string
  share_with_partner: boolean
}

export interface OnboardingState {
  completed: boolean
  not_sure: boolean
  answers: OnboardingAnswer[]
  shared_topics: string[]
  partner_shared_topics: string[]
  partner: { id: number; display_name: string }
}

export interface Question {
  id: number
  session_id: number
  profile_id: number
  order_index: number
  kind: 'main' | 'follow_up'
  text: string
  status: 'pending' | 'answered' | 'skipped'
  answer_text?: string
  answered_at?: string | null
}

export interface SessionSummary {
  id: number
  status: 'active' | 'completed' | 'cancelled'
  stage: SessionStage
  created_at: string
  completed_at: string | null
  ended_early: boolean
}

export type SessionStage = 'understanding' | 'partner_a' | 'partner_b' | 'analysis' | 'report'

export interface SessionState {
  session: {
    id: number
    room_id: number
    status: string
    stage: SessionStage
    first_speaker_id: number | null
    second_speaker_id: number | null
    transcript_consent: boolean
    ended_early: boolean
    started_at: string
    completed_at: string | null
    questions?: Question[]
  }
  active_speaker_id: number | null
  is_my_turn: boolean
  pending_count: number
  stage_complete: boolean
  last_answered_question_id: number | null
  safety: {
    my_check_done: boolean
    my_risk_level: string | null
    partner_check_done: boolean
    blocked: boolean
    guidance: string[]
    resources: string[]
  }
  consent: {
    mine: boolean
    partner: boolean
    both: boolean
  }
  report: Report | null
}

export interface SessionReflection {
  profile_id: number
  name: string
  is_me: boolean
  text: string | null
  withheld: boolean
}

export interface SessionReviewQuestion {
  id: number
  kind: 'main' | 'follow_up'
  text: string
  status: 'pending' | 'answered' | 'skipped'
  answer_text: string | null
  answer_withheld: boolean
  answered_at: string | null
  reflections: SessionReflection[]
}

export interface SessionReviewSpeaker {
  profile_id: number
  name: string
  is_me: boolean
  order: number
  answered: number
  skipped: number
  questions: SessionReviewQuestion[]
}

export interface SessionReview {
  session: {
    id: number
    room_id: number
    status: 'completed' | 'cancelled'
    stage: SessionStage
    first_speaker_id: number | null
    second_speaker_id: number | null
    transcript_consent: boolean
    ended_early: boolean
    started_at: string
    completed_at: string | null
  }
  room: { id: number; title: string }
  read_only: boolean
  consent: { mine: boolean; partner: boolean; both: boolean }
  speakers: SessionReviewSpeaker[]
  report_id: number | null
  safety: { my_check_done: boolean; partner_check_done: boolean }
}

export interface SafetyQuestion {
  key: string
  text: string
  good_when: boolean
}

export interface SafetyResult {
  risk_level: 'ok' | 'caution' | 'high'
  blocked: boolean
  guidance: string[]
  resources: string[]
}

export interface Report {
  id: number
  session_id: number
  room_id: number
  generated_by: string
  created_at: string
  session_overview: {
    couple?: string
    room?: string
    speakers?: string[]
    answers_recorded?: number
    shared_topics?: string[]
  }
  positive_aspects: string[]
  perspectives: { profile_id?: number; name: string; summary: string; highlights: string[] }[]
  shared_concerns: string[]
  possible_misunderstandings: string[]
  areas_to_improve: string[]
  practical_suggestions: string[]
  agreements_next_steps: string[]
  suggested_activities: string[]
  progress: { indicator: ProgressIndicator; summary: string }
  disclosures: { facts: string[]; interpretations: string[] }
  quotes?: { name: string; text: string }[]
  uncertainty_notes: string[]
  suggested_memories?: { content: string; scope: string; reason?: string }[]
}

export interface Memory {
  id: number
  room_id: number | null
  scope: 'private' | 'shared'
  status: 'suggested' | 'saved'
  source: string
  content: string
  archived: boolean
  created_at: string
  updated_at: string
  is_mine: boolean
  approvals: number[]
  awaiting_my_approval: boolean
}

export interface Agreement {
  id: number
  room_id: number
  text: string
  status: 'active' | 'done'
  created_at: string
}

export interface RoomDetail {
  room: Room
  sessions: SessionSummary[]
  reports: Report[]
  memories: Memory[]
  agreements: Agreement[]
  progress: {
    session_id: number
    created_at: string
    indicator: ProgressIndicator
    summary: string
  }[]
}

export interface ActivityItem {
  kind: 'session' | 'report' | 'memory' | 'agreement'
  id: number
  at: string
  room_id: number | null
  room_title: string
  status?: string
  stage?: string
  indicator?: ProgressIndicator
  summary?: string
  scope?: string
  preview?: string
}

export interface Overview {
  couple: Couple
  profile: { id: number; display_name: string }
  rooms: Room[]
  recent_reports: Report[]
  memories: Memory[]
  agreements: Agreement[]
}

export interface Health {
  status: string
  database: string
  ai_provider: string
  version: string
  disclaimer: string
}
