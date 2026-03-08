# WhatsApp Movie Recommendation Agent

An AI-powered movie recommendation system that uses WhatsApp as the chat interface, built with modular agentic architecture using LangGraph, OpenAI, and SQLite.

## Features

- **Natural Language Processing**: Understands queries like "funny movie for date night under 2 hours"
- **Intelligent Filtering**: Considers genre, mood, time, platform, language, viewing context
- **Personal Watchlist**: Users can add items via "Add [Movie Title] to watchlist" or accept recommendations
- **Watchlist Intelligence**: Tracks whether items were added via recommendation or user request
- **Personalization**: Learns user preferences over time from interactions and watchlist patterns
- **Rich Responses**: Includes title, brief, genre, time investment, platform availability, match reasoning

## Architecture

The system uses a modular agentic architecture with five specialized subagents:

1. **QueryParserAgent** - Extracts structured constraints from natural language and identifies watchlist operations
2. **RetrievalAgent** - Queries database for matching content candidates
3. **RecommendationAgent** - Uses LLM to select best options and format response
4. **WatchlistAgent** - Manages user watchlist (add items, view list, track source)
5. **MemoryAgent** - Manages persistent user preferences

## Tech Stack

- **Backend**: Python + FastAPI
- **Agent Framework**: LangGraph for workflow orchestration
- **LLM**: OpenAI API for natural language processing
- **Database**: SQLite with four tables (content_items, user_memory, user_watchlist, interaction_log)
- **WhatsApp Integration**: Twilio WhatsApp Sandbox
- **Deployment**: Render platform

## Quick Start

### 1. Clone and Setup

```bash
git clone <repository-url>
cd movie-selector-bot
pip install -r requirements.txt
```

### 2. Environment Configuration

Copy the environment template and fill in your API keys:

```bash
cp .env.example .env
```

Edit `.env` with your actual credentials:

- Get OpenAI API key from [OpenAI Platform](https://platform.openai.com/api-keys)
- Get Twilio credentials from [Twilio Console](https://console.twilio.com/)
- Set up Twilio WhatsApp Sandbox

### 3. Initialize Database

```bash
python -m db.seed
```

### 4. Run the Application

```bash
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### 5. Set Up WhatsApp Webhook

1. Go to Twilio Console > WhatsApp Sandbox
2. Set webhook URL to: `https://your-app-url.onrender.com/webhook/whatsapp`
3. Test by sending a message to the sandbox number

## Usage Examples

### Getting Recommendations

- "I want a funny movie for tonight"
- "Recommend a sci-fi show under 45 minutes"
- "Something romantic for date night on Netflix"
- "Light comedy series for the weekend"

### Managing Watchlist

- "Add Inception to my watchlist"
- "Show my watchlist"
- "Mark The Office as watched"
- "Remove Breaking Bad from watchlist"

### Mixed Queries

- "Recommend something from my watchlist for tonight"
- "Add comedy movies under 90 minutes to my watchlist"

## Database Schema

### content_items
- Movie/show catalog with metadata (title, genre, mood, time_minutes, platform, language, etc.)

### user_memory
- Persistent preferences (liked_genres, preferred_platforms, watch_patterns)

### user_watchlist
- Personal watchlist with source tracking (recommendation vs user_request)
- Viewing status, ratings, and notes

### interaction_log
- Query and response history for analytics and memory building

## Deployment

### Render Deployment

1. Connect your GitHub repository to Render
2. Create a new Web Service
3. Set environment variables in Render dashboard
4. Deploy with the provided `render.yaml` configuration

### Environment Variables for Production

Ensure all variables from `.env.example` are set in your production environment.

## Development

### Project Structure

```
movie-selector-bot/
├── app/                    # FastAPI application
├── routes/                 # API routes
├── agents/                 # Specialized agents
├── graph/                  # LangGraph workflow
├── db/                     # Database models and operations
├── services/               # External service integrations
├── prompts/                # LLM prompt templates
├── utils/                  # Utility functions
└── data/                   # Seed data
```

### Adding New Content

Edit `data/content_seed.csv` and run the seeding script:

```bash
python -m db.seed
```

### Customizing Prompts

Edit the prompt files in the `prompts/` directory to customize agent behavior.

## India Catalog Scale Rollout

Use this rollout sequence to safely scale provider-aware recommendations:

1. **Pilot (Top 1,000 titles)**  
   - Sync canonical metadata via TMDB.
   - Sync `content_offers` for `IN` and verify rent/buy vs subscription labels.
   - Validate at least one deep link per title.

2. **Quality Gates**
   - Recommendation pass-rate for "subscription-only" queries.
   - Rent/buy fallback correctness when subscription is unavailable.
   - Link-domain whitelist compliance for web fallback results.

3. **Progressive Expansion**
   - Expand to 10k titles by popularity deciles.
   - Enable nightly offer refresh and weekly rating/review refresh.
   - Track stale offers and provider mismatch rates.

4. **Operational Hardening**
   - Add monitoring for sync failures by provider.
   - Alert on country coverage drops and broken-link spikes.
   - Keep fallback confidence thresholds conservative before broad rollout.

## Troubleshooting

### Common Issues

1. **WhatsApp messages not received**: Check webhook URL and Twilio configuration
2. **OpenAI API errors**: Verify API key and check usage limits
3. **Database errors**: Ensure SQLite file permissions are correct

### Logs

Check application logs for detailed error information:

```bash
tail -f app.log
```

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Add tests if applicable
5. Submit a pull request

## License

MIT License - see LICENSE file for details.