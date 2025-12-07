package com.aravind.booster.dto;

import java.util.List;

public class NlpMcqResponse {
    private List<NlpMcqQuestionDto> questions;

    public NlpMcqResponse() {}

    public List<NlpMcqQuestionDto> getQuestions() {
        return questions;
    }

    public void setQuestions(List<NlpMcqQuestionDto> questions) {
        this.questions = questions;
    }
}
