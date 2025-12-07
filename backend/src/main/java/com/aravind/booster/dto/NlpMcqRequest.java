package com.aravind.booster.dto;

import java.util.List;

public class NlpMcqRequest {
    private List<NlpArticleDto> articles;
    private int maxQuestions;

    public NlpMcqRequest() {}

    public NlpMcqRequest(List<NlpArticleDto> articles, int maxQuestions) {
        this.articles = articles;
        this.maxQuestions = maxQuestions;
    }

    public List<NlpArticleDto> getArticles() {
        return articles;
    }

    public void setArticles(List<NlpArticleDto> articles) {
        this.articles = articles;
    }

    public int getMaxQuestions() {
        return maxQuestions;
    }

    public void setMaxQuestions(int maxQuestions) {
        this.maxQuestions = maxQuestions;
    }
}
