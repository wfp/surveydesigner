import { ComponentProps, PropsWithChildren } from "react";
import { Wrapper } from "@wfp/react";
import { FeedbackLocation } from "../Feedback/Feedback.interface";

export interface MainLayoutProps extends PropsWithChildren {
  title?: string;
  subTitle?: string;
  feedbackWidth?: ComponentProps<typeof Wrapper>["pageWidth"];
  // Where the user is, sent with feedback. Defaults to the page title.
  feedback?: FeedbackLocation;
}
