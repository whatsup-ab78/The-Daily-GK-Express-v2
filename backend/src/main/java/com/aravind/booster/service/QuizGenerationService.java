package com.aravind.booster.service;

import com.aravind.booster.dto.*;
import com.aravind.booster.model.Article;
import com.aravind.booster.model.DailyQuiz;
import com.aravind.booster.model.Question;
import com.aravind.booster.repository.ArticleRepository;
import com.aravind.booster.repository.DailyQuizRepository;
import com.aravind.booster.repository.QuestionRepository;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.http.*;
import org.springframework.stereotype.Service;
import org.springframework.web.client.RestTemplate;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.*;
import java.util.stream.Collectors;

@Service
public class QuizGenerationService {

    private final DailyQuizRepository dailyQuizRepository;
    private final QuestionRepository questionRepository;
    private final ArticleRepository articleRepository;
    private final ObjectMapper objectMapper;
    private final RestTemplate restTemplate;

    private final String NLP_SERVICE_URL = "http://localhost:8001/generate-mcq";

    public QuizGenerationService(
            DailyQuizRepository dailyQuizRepository,
            QuestionRepository questionRepository,
            ArticleRepository articleRepository,
            ObjectMapper objectMapper,
            RestTemplate restTemplate
    ) {
        this.dailyQuizRepository = dailyQuizRepository;
        this.questionRepository = questionRepository;
        this.articleRepository = articleRepository;
        this.objectMapper = objectMapper;
        this.restTemplate = restTemplate;
    }

    public DailyQuiz generateQuizForDate(LocalDate date) {
        Optional<DailyQuiz> existing = dailyQuizRepository.findByQuizDate(date);
        if (existing.isPresent()) {
            return existing.get();
        }

        List<Article> articles = articleRepository.findByPublishedDate(date);
        if (articles.size() < 4) {
            throw new IllegalStateException("Not enough articles to generate quiz for " + date);
        }

        // Create the quiz entity
        DailyQuiz quiz = new DailyQuiz();
        quiz.setQuizDate(date);
        quiz.setGeneratedAt(LocalDateTime.now());
        quiz = dailyQuizRepository.save(quiz);

        // Map to NLP DTOs
        List<NlpArticleDto> nlpArticles = articles.stream()
                .map(a -> new NlpArticleDto(
                        a.getId(),
                        a.getTitle(),
                        a.getContent()
                ))
                .collect(Collectors.toList());

        NlpMcqRequest requestBody = new NlpMcqRequest(nlpArticles, 10);

        HttpHeaders headers = new HttpHeaders();
        headers.setContentType(MediaType.APPLICATION_JSON);

        HttpEntity<NlpMcqRequest> httpEntity = new HttpEntity<>(requestBody, headers);

        ResponseEntity<NlpMcqResponse> response = restTemplate.exchange(
                NLP_SERVICE_URL,
                HttpMethod.POST,
                httpEntity,
                NlpMcqResponse.class
        );

        NlpMcqResponse nlpResponse = response.getBody();
        if (nlpResponse == null || nlpResponse.getQuestions() == null) {
            throw new IllegalStateException("NLP service returned no questions");
        }

        List<Question> questions = new ArrayList<>();

        for (NlpMcqQuestionDto qdto : nlpResponse.getQuestions()) {
            Article sourceArticle = articles.stream()
                    .filter(a -> a.getId().equals(qdto.getArticleId()))
                    .findFirst()
                    .orElse(null);

            if (sourceArticle == null) continue;

            Question q = new Question();
            q.setDailyQuiz(quiz);
            q.setSourceArticle(sourceArticle);
            q.setText(qdto.getText());
            q.setCorrectAnswer(qdto.getCorrectAnswer());

            try {
                String optionsJson = objectMapper.writeValueAsString(qdto.getOptions());
                q.setOptionsJson(optionsJson);
            } catch (Exception e) {
                continue;
            }

            questions.add(q);
        }

        questionRepository.saveAll(questions);
        quiz.setQuestions(questions);
        return quiz;
    }
}
