export type FeedbackSentiment = "POSITIVE" | "NEGATIVE";

export interface FeedbackTopic {
  code: string;
  label: string;
}

export const FEEDBACK_MESSAGE_MAX_LENGTH = 1000;

export interface FeedbackLocation {
  page: string;
  pageKey?: string;
  surveyName?: string;
  surveyUuid?: string;
}

export interface FeedbackModalProps {
  sentiment: FeedbackSentiment | null;
  location: FeedbackLocation;
  onClose: (sent: boolean) => void;
}
