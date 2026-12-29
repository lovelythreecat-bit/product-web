-- Local MySQL volume bootstrap only. Never run on an existing instance.
ALTER USER 'root'@'localhost' IDENTIFIED BY 'TEST_ONLY_root_local';
CREATE DATABASE ecommerce_ai_dev CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE USER 'ecommerce_dev'@'%' IDENTIFIED BY 'TEST_ONLY_dev_local';
GRANT ALL PRIVILEGES ON ecommerce_ai_dev.* TO 'ecommerce_dev'@'%';
