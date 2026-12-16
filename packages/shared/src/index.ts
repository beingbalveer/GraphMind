export type NodeType = 'root_prompt' | 'response' | 'branch_prompt' | 'concept';
export type MessageRole = 'user' | 'assistant' | 'system';

export interface Position {
  x: number;
  y: number;
}

export interface GraphNode {
  id: string;
  workspaceId: string;
  nodeType: NodeType;
  content: string;
  position: Position;
  metadata?: Record<string, unknown>;
  createdAt: string;
}

export interface GraphEdge {
  id: string;
  workspaceId: string;
  sourceNodeId: string;
  targetNodeId: string;
  label?: string;
  metadata?: Record<string, unknown>;
  createdAt: string;
}

export interface Workspace {
  id: string;
  userId: string;
  title: string;
  metadata?: Record<string, unknown>;
  createdAt: string;
  updatedAt: string;
}

export interface HealthCheckResponse {
  status: string;
  service: string;
  version: string;
  timestamp: string;
  environment: string;
}

/**
 * Phase 2 Tree-Structured Branching Domain Models
 */

export interface FileAttachment {
  id: string;
  name: string;
  sizeBytes: number;
  mimeType: string;
  fileCategory?: string;
  url?: string;
  data?: string;
  extractedText?: string;
  metadata?: Record<string, unknown>;
}

export interface TreeNode {
  id: string;
  parentId: string | null;
  childrenIds: string[];
  role: MessageRole;
  content: string;
  highlightedContext?: string | null;
  provider?: string | null;
  model?: string | null;
  attachments?: FileAttachment[];
  createdAt: string;
  metadata?: Record<string, unknown>;
}

export interface CreateNodeParams {
  id?: string;
  parentId?: string | null;
  role: MessageRole;
  content: string;
  highlightedContext?: string | null;
  provider?: string | null;
  model?: string | null;
  attachments?: FileAttachment[];
  metadata?: Record<string, unknown>;
}

export interface ConversationTree {
  id: string;
  rootNodeId: string;
  activeNodeId: string;
  nodes: Record<string, TreeNode>;
  createdAt: string;
  updatedAt: string;
}

/**
 * Phase 6 Knowledge State & Mastery Modeling Domain Types
 */

export type ConceptMasteryLevel =
  | 'unexplored'
  | 'explored'
  | 'quizzed'
  | 'mastered'
  | 'stale';

export interface Concept {
  id: string;
  workspaceId: string;
  name: string;
  description?: string | null;
  masteryLevel: ConceptMasteryLevel;
  confidenceScore: number;
  timesQuizzed: number;
  timesCorrect: number;
  lastReviewedAt?: string | null;
  nodeIds?: string[];
  metadata?: Record<string, unknown>;
  createdAt: string;
  updatedAt: string;
}

export interface ConceptMasteryDistribution {
  unexplored: number;
  explored: number;
  quizzed: number;
  mastered: number;
  stale: number;
}

export interface WorkspaceMasterySummary {
  workspaceId: string;
  totalConcepts: number;
  overallScore: number;
  distribution: ConceptMasteryDistribution;
  topMastered: Concept[];
  needingReview: Concept[];
  concepts: Concept[];
}

export interface ConceptCreateInput {
  name: string;
  description?: string | null;
  masteryLevel?: ConceptMasteryLevel;
  confidenceScore?: number;
  nodeIds?: string[];
  metadata?: Record<string, unknown>;
}

export interface ConceptUpdateInput {
  name?: string;
  description?: string | null;
  masteryLevel?: ConceptMasteryLevel;
  confidenceScore?: number;
  timesQuizzed?: number;
  timesCorrect?: number;
  quizResult?: boolean;
  metadata?: Record<string, unknown>;
}

/**
 * Phase 7 Mastery Heatmap & "Rabbit Hole" Depth Tracker
 */

export type HeatTemperature = 'cold' | 'cool' | 'warm' | 'hot';
export type ExplorationDepth = 'surface' | 'moderate' | 'deep' | 'mastered';

export interface HeatmapThresholds {
  coldMax: number;
  coolMax: number;
  warmMax: number;
  surfaceMaxQuestions: number;
  moderateMinQuestions: number;
  deepMinQuestions: number;
  moderateMinBranches: number;
  deepMinBranches: number;
}

export interface HeatmapScaleBand {
  temperature: HeatTemperature;
  label: string;
  minScore: number;
  maxScore?: number | null;
  description: string;
}

export interface HeatmapDepthLevel {
  depth: ExplorationDepth;
  label: string;
  description: string;
}

export interface HeatmapLegend {
  scale: HeatmapScaleBand[];
  depthLevels: HeatmapDepthLevel[];
  thresholds: HeatmapThresholds;
}

export interface NodeHeatmapEntry {
  nodeId: string;
  temperature: HeatTemperature;
  heatScore: number;
  depth: ExplorationDepth;
  questionsAsked: number;
  branchCount: number;
  conceptIds: string[];
  conceptNames: string[];
  masteryLevel?: ConceptMasteryLevel | null;
  confidenceScore: number;
  quizCompleted: boolean;
  quizAccuracy?: number | null;
  spacedRepetitionPresent: boolean;
  spacedRepetitionPassed: boolean;
  lastInteractionAt?: string | null;
  depthSignals: string[];
  heatRationale: string;
}

export interface WorkspaceMasteryHeatmap {
  workspaceId: string;
  generatedAt: string;
  stalenessDays: number;
  nodes: Record<string, NodeHeatmapEntry>;
  legend: HeatmapLegend;
}

export type KnowledgeGapSeverity = 'high' | 'medium' | 'low';
export type KnowledgeGapStatus =
  | 'missing'
  | 'unexplored'
  | 'stale'
  | 'weak_retention';

export interface KnowledgeGap {
  id: string;
  conceptName: string;
  domain: string;
  severity: KnowledgeGapSeverity;
  status: KnowledgeGapStatus;
  dependentConcepts: string[];
  rationale: string;
  suggestedAction: string;
  foundationalImportance: string;
  prerequisiteIds?: string[];
  explorationDepth?: ExplorationDepth;
  priorityScore?: number;
  priorityRank?: number;
  priorityFactors?: string[];
}

export interface GapAnalysisResponse {
  workspaceId: string;
  analyzedAt: string;
  totalGaps: number;
  highSeverityCount: number;
  mediumSeverityCount: number;
  gaps: KnowledgeGap[];
  exploredDomains: string[];
}

export type TopicReadiness =
  | 'ready_to_unlock'
  | 'prerequisites_in_progress'
  | 'exploratory';

export interface TopicRecommendation {
  id: string;
  topicName: string;
  domain: string;
  readiness: TopicReadiness;
  readinessScore: number;
  rationale: string;
  unlockedBy: string[];
  futureUnlocks: string[];
  suggestedPrompt: string;
  importance: string;
}

export interface NextTopicsResponse {
  workspaceId: string;
  recommendations: TopicRecommendation[];
  activeFrontierDomains: string[];
  generatedAt: string;
}

export type TimelineEventType =
  | 'node_created'
  | 'branch_created'
  | 'concept_explored'
  | 'concept_mastered';

export interface TimelineEvent {
  id: string;
  timestamp: string;
  eventType: TimelineEventType;
  title: string;
  description?: string | null;
  entityId: string;
  isMilestone: boolean;
  metadata?: Record<string, unknown>;
}

export interface WorkspaceTimelineResponse {
  workspaceId: string;
  startTime?: string | null;
  endTime?: string | null;
  totalEvents: number;
  events: TimelineEvent[];
  milestones: TimelineEvent[];
}

/**
 * Node-Linked Flashcard Domain Types
 */

export interface Flashcard {
  id: string;
  workspaceId: string;
  sourceNodeId: string;
  question: string;
  answer: string;
  position: number;
  createdAt: string;
  updatedAt: string;
}

export interface FlashcardGenerateInput {
  count?: number;
  replaceExisting?: boolean;
  provider?: string;
  model?: string;
  apiKey?: string;
  baseUrl?: string;
}

export interface FlashcardUpdateInput {
  question?: string;
  answer?: string;
}


/**
 * Phase 7 FSRS Spaced Repetition, Review Queue & Decay Alerts
 */

export type ReviewRating = 'again' | 'hard' | 'good' | 'easy';

export interface FlashcardSchedule {
  flashcardId: string;
  difficulty: number;
  stability: number;
  retrievability: number;
  dueAt: string;
  lastReviewAt: string;
  reps: number;
  lapses: number;
  state: string;
  elapsedDays: number;
  scheduledDays: number;
}

export interface ReviewQueueCard {
  id: string;
  workspaceId: string;
  sourceNodeId: string;
  chatId: string | null;
  sourceExcerpt: string | null;
  question: string;
  answer: string;
  position: number;
  createdAt: string;
  updatedAt: string;
  isNew: boolean;
  isDue: boolean;
  overdueDays: number;
  dueAt: string | null;
  schedule: FlashcardSchedule | null;
}

export interface ReviewQueueResponse {
  workspaceId: string;
  items: ReviewQueueCard[];
  total: number;
  limit: number;
  offset: number;
  dueToday: number;
  overdue: number;
  asOf: string;
}

export interface ReviewSummary {
  workspaceId: string;
  dueToday: number;
  overdue: number;
  totalCards: number;
  reviewedToday: number;
  totalReviews: number;
  atRisk: number;
  nextDueAt: string | null;
  asOf: string;
}

export interface ReviewGradeResponse {
  workspaceId: string;
  flashcardId: string;
  rating: ReviewRating;
  reviewedAt: string;
  nextDueAt: string;
  intervalDays: number;
  elapsedDays: number;
  retrievabilityAtReview: number;
  schedule: FlashcardSchedule;
}

export interface RatingDistribution {
  again: number;
  hard: number;
  good: number;
  easy: number;
}

export interface UpcomingReviewBucket {
  date: string;
  count: number;
}

export interface ReviewStats {
  workspaceId: string;
  totalCards: number;
  newCards: number;
  reviewedCards: number;
  dueToday: number;
  overdue: number;
  totalReviews: number;
  reviewsToday: number;
  retentionRate: number;
  ratingDistribution: RatingDistribution;
  averageDifficulty: number;
  averageStability: number;
  upcoming: UpcomingReviewBucket[];
  asOf: string;
}

export interface DecayAlert {
  nodeId: string;
  chatId: string | null;
  excerpt: string;
  minRetrievability: number;
  daysSinceReview: number;
  dueCards: number;
  totalCards: number;
  atRiskCards: number;
  topicIds: string[];
  flashcardIds: string[];
  isStale: boolean;
  belowThreshold: boolean;
  lastReviewAt: string;
}

export interface DecayAlertsResponse {
  workspaceId: string;
  threshold: number;
  staleDays: number;
  asOf: string;
  alerts: DecayAlert[];
}

/**
 * Active Learning Modes (Analogy Builder, Concept Comparison Challenge)
 */

export type AnalogyVote = 'resonated' | 'not_resonated';

export interface AnalogyGenerationConfig {
  provider?: string;
  model?: string;
  apiKey?: string;
  baseUrl?: string;
}

/**
 * Feynman Mode ("Teach It Back") Domain Types
 */

export type TeachBackVerdict = 'adequate' | 'needs_revision';
export type TeachBackSessionStatus = 'active' | 'completed';

export interface TeachBackJargonTerm {
  term: string;
  explanation: string;
}

export interface TeachBackEvaluationPayload {
  verdict: TeachBackVerdict;
  strengths: string[];
  jargonTerms: TeachBackJargonTerm[];
  gaps: string[];
  probingQuestions: string[];
  summary: string;
}

export interface TeachBackEvaluation {
  id: string;
  sessionId: string;
  revision: number;
  explanation: string;
  evaluation: TeachBackEvaluationPayload;
  adequate: boolean;
  provider?: string | null;
  model?: string | null;
  createdAt: string;
}

export interface TeachBackSession {
  id: string;
  workspaceId: string;
  nodeId: string;
  status: TeachBackSessionStatus;
  completedAt?: string | null;
  completedByEvaluationId?: string | null;
  evaluations: TeachBackEvaluation[];
  latestEvaluation?: TeachBackEvaluation | null;
  canComplete: boolean;
  createdAt: string;
  updatedAt: string;
}

export interface TeachBackEvaluationInput {
  explanation: string;
  provider?: string;
  model?: string;
  apiKey?: string;
  baseUrl?: string;
}

/**
 * Debate Mode Domain Types
 */

export type DebateSide = 'a' | 'b';
export type DebateSessionStatus = 'active' | 'summarized' | 'exited';
export type DebateSpeaker = 'learner' | 'opponent' | 'moderator';

export interface DebateViewpoint {
  side: DebateSide;
  title: string;
  thesis: string;
  keyArguments: string[];
}

export interface DebateTurn {
  id: string;
  sessionId: string;
  turnIndex: number;
  speaker: DebateSpeaker;
  content: string;
  createdAt: string;
}

export interface DebateSession {
  id: string;
  workspaceId: string;
  nodeId?: string | null;
  topic: string;
  status: DebateSessionStatus;
  learnerSide?: DebateSide | null;
  viewpoints: DebateViewpoint[];
  openingPrompt: string;
  summary?: string | null;
  turns: DebateTurn[];
  createdAt: string;
  updatedAt: string;
  closedAt?: string | null;
}

export interface DebateSessionCreateInput {
  nodeId?: string;
  topic?: string;
}

export interface DebateTurnInput {
  content: string;
  side?: DebateSide;
}

/**
 * Weekly Knowledge Report Domain Types
 */

export type WeeklyReportItemType =
  | 'knowledge_gap'
  | 'connection_suggestion'
  | 'shallow_exploration';
export type WeeklyReportItemStatus = 'open' | 'adopted' | 'linked' | 'explored';
export type WeeklyReportAction = 'adopt_gap' | 'create_link' | 'explore';

export interface WeeklyReportItem {
  id: string;
  reportId: string;
  type: WeeklyReportItemType;
  status: WeeklyReportItemStatus;
  position: number;
  payload: Record<string, unknown>;
  rationale: string;
  actedAt?: string | null;
  actionResult?: Record<string, unknown> | null;
}

export interface WeeklyReportInsightConcept {
  id: string;
  name: string;
  domain?: string | null;
}

export interface WeeklyReportInsight {
  conceptA: WeeklyReportInsightConcept;
  conceptB: WeeklyReportInsightConcept;
  relation: string;
  rationale: string;
}

export interface WeeklyKnowledgeReport {
  id: string;
  workspaceId: string;
  weekStart: string;
  weekEnd: string;
  generatedAt: string;
  dismissedAt?: string | null;
  dismissed: boolean;
  insight?: WeeklyReportInsight | null;
  items: WeeklyReportItem[];
}

export interface WeeklyReportActionResponse {
  item: WeeklyReportItem;
  result: Record<string, unknown>;
}

export interface AnalogyItem {
  id: string;
  background: string;
  title: string;
  text: string;
  explanation?: string | null;
  vote?: AnalogyVote | null;
}

export interface AnalogySet {
  nodeId: string;
  generationId?: string | null;
  analogies: AnalogyItem[];
  createdAt?: string | null;
}

export interface ComparisonDimension {
  label: string;
  conceptA: string;
  conceptB: string;
}

export interface ComparisonExercise {
  id: string;
  prompt: string;
  hint?: string | null;
}

export interface ComparisonAttemptResult {
  exerciseId: string;
  submitted: string;
  correct: boolean;
  correctAnswers: string[];
  explanation: string;
}

export interface ComparisonAttempt {
  id: string;
  comparisonId: string;
  clientAttemptId: string;
  attemptNumber: number;
  answers: Record<string, string>;
  results: ComparisonAttemptResult[];
  correctCount: number;
  totalCount: number;
  createdAt: string;
}

export interface Comparison {
  id: string;
  workspaceId: string;
  nodeAId: string;
  nodeBId: string;
  conceptA: string;
  conceptB: string;
  summary: string;
  dimensions: ComparisonDimension[];
  exercises: ComparisonExercise[];
  createdAt: string;
  latestAttempt?: ComparisonAttempt | null;
}

export interface ComparisonGenerateInput extends AnalogyGenerationConfig {
  nodeAId: string;
  nodeBId: string;
}

export interface ComparisonAttemptInput {
  attemptId: string;
  answers: Record<string, string>;
}

export * from './tree-utils';
