import React, { memo, useEffect } from "react";
import { Loading, Wrapper } from "@wfp/react";
import { useAppDispatch, useAppSelector } from "../../redux/store";

import Nav from "../Nav";
import Footer from "../Footer";
import Notification from "../Notification";
import { MainLayoutProps } from "./Layout.interface";
import MaintenanceNotification from "../MaintenanceNotification";
import Feedback from "../Feedback";

function MainLayout(props: MainLayoutProps) {
  const { children, title, subTitle, feedback, feedbackWidth } = props;
  const { isLoading } = useAppSelector((state) => state.app);
  const isLogged = useAppSelector((state) => state.auth.is_logged);
  const dispatch = useAppDispatch();
  useEffect(() => {
    document.title = `${title} | WFP Survey Designer`;
  }, [title]);

  const location = feedback ?? { page: title ?? "" };
  const feedbackControl = isLogged && (
    <Feedback
      key={JSON.stringify([
        location.pageKey,
        location.page,
        location.surveyUuid,
      ])}
      {...location}
    />
  );

  return (
    <>
      <Nav />
      <MaintenanceNotification />
      {title && (
        <Wrapper pageWidth="lg" spacing="md">
          <h2>{title}</h2>
          {subTitle && (
            <p
              style={{
                color: "#A9A9A9",
              }}
            >
              {subTitle}
            </p>
          )}
        </Wrapper>
      )}
      <Wrapper background="lighter" pageWidth="lg" spacing="lg">
        {children}
        {isLoading && (
          <Loading
            data-testid="loading-indicator"
            active
            small={false}
            withOverlay
          />
        )}
        {isLogged && feedbackWidth ? (
          <Wrapper pageWidth={feedbackWidth} className="feedback-frame">
            {feedbackControl}
          </Wrapper>
        ) : (
          feedbackControl
        )}
        <Notification />
      </Wrapper>
      <Footer />
    </>
  );
}

export default memo(MainLayout);
