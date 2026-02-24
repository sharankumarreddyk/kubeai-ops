package com.example.demo;

import io.micrometer.core.instrument.Counter;
import io.micrometer.core.instrument.MeterRegistry;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

import java.time.Instant;
import java.util.Map;

@SpringBootApplication
@RestController
public class DemoApplication {

    private static final Logger log = LoggerFactory.getLogger(DemoApplication.class);
    private final Counter demoCounter;

    public DemoApplication(MeterRegistry registry) {
        this.demoCounter = Counter.builder("demo_requests_total")
                .description("Total demo endpoint requests")
                .register(registry);
    }

    public static void main(String[] args) {
        SpringApplication.run(DemoApplication.class, args);
    }

    @GetMapping("/api/demo")
    public Map<String, Object> demo() {
        demoCounter.increment();
        log.info("Demo endpoint called");
        return Map.of(
            "message", "Hello from Spring Boot!",
            "timestamp", Instant.now().toString()
        );
    }
}
