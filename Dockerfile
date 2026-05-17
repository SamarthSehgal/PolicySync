# Use official lightweight Python image
FROM python:3.10-slim

# Set working directory
WORKDIR /app

# Copy requirements first to leverage Docker cache
COPY requirements.txt .

# Install dependencies
# We add build-essential for some system libraries if needed
RUN apt-get update && apt-get install -y build-essential && \
    pip install --no-cache-dir -r requirements.txt

# Copy the entire project into the container
COPY . .

# Expose the port Streamlit runs on
EXPOSE 8080

# Configure Streamlit to run on port 8080 (Cloud Run requirement)
ENV STREAMLIT_SERVER_PORT=8080
ENV STREAMLIT_SERVER_ADDRESS=0.0.0.0

# Vertex AI configuration (override at deploy time via --set-env-vars)
# On Cloud Run, authentication uses the service's attached IAM service account
ENV GOOGLE_CLOUD_LOCATION=us-central1

# Command to run the app
CMD ["streamlit", "run", "main.py"] 