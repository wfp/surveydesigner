import React, { memo } from "react";
import { useTranslation } from "react-i18next";
import { Empty, Button, Story, Wrapper } from "@wfp/react";
import { useAppSelector } from "../../redux/store";
import Feedback from "../../components/Feedback";

import { RotateIcon } from "./styles";

function NotFound() {
  const { t } = useTranslation();
  const isLogged = useAppSelector((state) => state.auth.is_logged);
  return (
    <div>
      <Wrapper pageWidth="lg" spacing="md">
        <Story className="wfp--story__center wfp--story__full-height">
          <Empty
            kind="large"
            icon={<RotateIcon />}
            button={<Button href="/">home</Button>}
          >
            <h2 className="wfp--story__title">
              Sorry, the page you’re looking for doesn’t exist or may have been
              moved.
            </h2>
          </Empty>
        </Story>
        {isLogged && <Feedback page={t("feedback.pages.notFound")} />}
      </Wrapper>
    </div>
  );
}

export default memo(NotFound);
