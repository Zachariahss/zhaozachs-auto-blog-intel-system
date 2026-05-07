
/*!40101 SET @OLD_CHARACTER_SET_CLIENT=@@CHARACTER_SET_CLIENT */;
/*!40101 SET @OLD_CHARACTER_SET_RESULTS=@@CHARACTER_SET_RESULTS */;
/*!40101 SET @OLD_COLLATION_CONNECTION=@@COLLATION_CONNECTION */;
/*!50503 SET NAMES utf8mb4 */;
/*!40103 SET @OLD_TIME_ZONE=@@TIME_ZONE */;
/*!40103 SET TIME_ZONE='+00:00' */;
/*!40014 SET @OLD_UNIQUE_CHECKS=@@UNIQUE_CHECKS, UNIQUE_CHECKS=0 */;
/*!40014 SET @OLD_FOREIGN_KEY_CHECKS=@@FOREIGN_KEY_CHECKS, FOREIGN_KEY_CHECKS=0 */;
/*!40101 SET @OLD_SQL_MODE=@@SQL_MODE, SQL_MODE='NO_AUTO_VALUE_ON_ZERO' */;
/*!40111 SET @OLD_SQL_NOTES=@@SQL_NOTES, SQL_NOTES=0 */;

LOCK TABLES `sources` WRITE;
/*!40000 ALTER TABLE `sources` DISABLE KEYS */;
INSERT INTO `sources` (`id`, `name`, `category`, `display_name`, `display_name_cn`, `icon`, `priority`, `search_keywords`, `enabled`, `created_at`) VALUES (1,'github_trending','opensource','GitHub Trending','GitHub 趋势','⭐',4,'GitHub trending repositories today',1,'2026-05-05 09:31:01'),(2,'huggingface_models','opensource','HuggingFace Models','HuggingFace 模型','🤗',2,'HuggingFace trending models today',1,'2026-05-05 09:31:01'),(3,'huggingface_papers','opensource','HuggingFace Papers','HuggingFace 论文','📄',3,'HuggingFace daily papers',1,'2026-05-05 09:31:01'),(4,'huggingface_datasets','opensource','HF Datasets','HuggingFace 数据集','📊',5,'HuggingFace trending datasets',1,'2026-05-05 09:31:01'),(5,'papers_with_code','paper','Papers with Code','Papers with Code','📝',4,'Papers with Code most popular this week',1,'2026-05-05 09:31:01'),(6,'arxiv','paper','ArXiv','ArXiv 论文','🎓',6,'ArXiv AI machine learning popular',1,'2026-05-05 09:31:01'),(7,'techcrunch','media','TechCrunch','TechCrunch','📰',7,'TechCrunch AI latest',1,'2026-05-05 09:31:01'),(8,'the_verge','media','The Verge','The Verge','📱',8,'The Verge AI tech',1,'2026-05-05 09:31:01'),(9,'venturebeat','media','VentureBeat','VentureBeat','💼',9,'VentureBeat AI news',1,'2026-05-05 09:31:01'),(10,'机器之心','media','JiQiZhiXin','机器之心','🧠',10,'机器之心 AI 最新',1,'2026-05-05 09:31:01'),(11,'量子位','media','LiangZiWei','量子位','🔬',11,'量子位 AI 快讯',1,'2026-05-05 09:31:01'),(12,'36kr','media','36Kr','36氪','💰',12,'36氪 AI 融资 科技',1,'2026-05-05 09:31:01'),(13,'google_ai','company','Google AI','Google AI','🔍',13,'Google AI blog latest',1,'2026-05-05 09:31:01'),(14,'meta_ai','company','Meta AI','Meta AI','📘',14,'Meta AI research latest',1,'2026-05-05 09:31:01'),(15,'openai','company','OpenAI','OpenAI','⚡',15,'OpenAI blog updates',1,'2026-05-05 09:31:01'),(16,'anthropic','company','Anthropic','Anthropic','🟠',16,'Anthropic Claude news',1,'2026-05-05 09:31:01'),(17,'nvidia','company','NVIDIA','NVIDIA','🟢',17,'NVIDIA AI latest news',1,'2026-05-05 09:31:01'),(18,'mistral','company','Mistral','Mistral','💜',18,'Mistral AI news',1,'2026-05-05 09:31:01'),(19,'deepseek','company','DeepSeek','DeepSeek','🐋',19,'DeepSeek Qwen Kimi latest news',1,'2026-05-05 09:31:01'),(20,'karpathy','blog','Andrej Karpathy','Andrej Karpathy','🧑‍🏫',20,'Andrej Karpathy blog AI',1,'2026-05-05 09:31:01'),(21,'simon_willison','blog','Simon Willison','Simon Willison','🧑‍💻',21,'Simon Willison LLM blog',1,'2026-05-05 09:31:01'),(22,'product_hunt','opensource','Product Hunt','Product Hunt','🚀',22,'Product Hunt trending AI tools',1,'2026-05-05 09:31:01'),(23,'hacker_news','social','Hacker News','Hacker News','🔶',23,'Hacker News front page tech',1,'2026-05-05 09:31:01'),(24,'andrew_ng','blog','Andrew Ng','Andrew Ng','🎯',24,'Andrew Ng The Batch latest',1,'2026-05-05 09:31:01'),(25,'apple_ml','company','Apple ML','Apple 机器学习','🍎',25,'Apple Machine Learning research',1,'2026-05-05 09:31:01'),(26,'github_24h','opensource','GitHub 24h Rising','GitHub 24小时新星','⚡',1,'github ai llm agent new repos 24h',1,'2026-05-06 11:45:04'),(27,'github_7d','opensource','GitHub 7d Rising','GitHub 7日新星','🚀',2,'github ai llm agent new repos 7d',1,'2026-05-06 11:45:04'),(28,'github_30d','opensource','GitHub 30d Rising','GitHub 30日新星','🌙',3,'github ai llm agent new repos 30d',1,'2026-05-06 11:45:04');
/*!40000 ALTER TABLE `sources` ENABLE KEYS */;
UNLOCK TABLES;
/*!40103 SET TIME_ZONE=@OLD_TIME_ZONE */;

/*!40101 SET SQL_MODE=@OLD_SQL_MODE */;
/*!40014 SET FOREIGN_KEY_CHECKS=@OLD_FOREIGN_KEY_CHECKS */;
/*!40014 SET UNIQUE_CHECKS=@OLD_UNIQUE_CHECKS */;
/*!40101 SET CHARACTER_SET_CLIENT=@OLD_CHARACTER_SET_CLIENT */;
/*!40101 SET CHARACTER_SET_RESULTS=@OLD_CHARACTER_SET_RESULTS */;
/*!40101 SET COLLATION_CONNECTION=@OLD_COLLATION_CONNECTION */;
/*!40111 SET SQL_NOTES=@OLD_SQL_NOTES */;

